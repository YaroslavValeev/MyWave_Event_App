"""P1-03a: the gate refuses a session/connection with an already open transaction."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select, text

from app.p1_03a_approval_gate import live_auth
from app.p1_03a_approval_gate.constants import APPROVAL_A_ID
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
)
from app.p1_03a_approval_gate.errors import GateDeniedError, OpenTransactionDenied
from app.p1_03a_approval_gate.fixtures import (
    SYNTHETIC_ARTIFACT_BYTES,
    SYNTHETIC_PAYLOAD,
    TARGET_VERSION_A,
    m02_org_ref_a,
    make_approval_request,
    new_session_store,
    prepare_gate_session,
    simulated_approve_command,
)
from app.p1_03a_approval_gate.live_auth import (
    create_approval_live,
    decide_live,
    execute_live,
    issue_gate_bearer,
    replay_live,
    revoke_live,
)
from app.p1_03a_approval_gate.models import ApprovalRequestRow, AuditEventRow
from app.p1_03a_approval_gate.store import (
    assert_session_txn_closed,
    count_artifacts,
    get_approval_row,
    read_only_scope,
)


@pytest.fixture()
def env():
    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    sess = factory()
    prepare_gate_session(sess)
    sess.commit()
    try:
        yield engine, factory, sess, new_session_store()
    finally:
        sess.close()
        engine.dispose()


def _create(sess, store, bearer):
    return create_approval_live(
        sess, store, bearer, make_approval_request(), m02_org_ref=m02_org_ref_a()
    )


def _run(fn, sess, store, bearer):
    return fn(
        sess,
        store,
        bearer,
        APPROVAL_A_ID,
        idempotency_key="p1-03a-idem-open-tx",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )


def _count(sess, model) -> int:
    return sess.scalar(select(func.count()).select_from(model))


@pytest.fixture()
def auth_spy(monkeypatch):
    calls: list[str] = []
    real = live_auth.resolve_live_scope

    def spy(*args, **kwargs):
        calls.append(kwargs["action"])
        return real(*args, **kwargs)

    monkeypatch.setattr(live_auth, "resolve_live_scope", spy)
    return calls


def _open_by_read(sess):
    sess.execute(text("SELECT 1"))


def _open_by_begin(sess):
    sess.begin()


def _open_by_write(sess):
    sess.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _open_nested(sess):
    sess.begin_nested()


@pytest.mark.parametrize(
    "opener", [_open_by_read, _open_by_begin, _open_by_write, _open_nested]
)
def test_open_session_transaction_refused_before_auth_and_state(env, auth_spy, opener):
    _engine, factory, sess, store = env
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    opener(sess)

    with pytest.raises(GateDeniedError) as excinfo:
        _create(sess, store, agent)
    assert type(excinfo.value) is OpenTransactionDenied

    assert auth_spy == []
    assert sess.in_transaction(), "the caller's transaction must not be closed by the gate"
    sess.rollback()
    observe = factory()
    assert _count(observe, ApprovalRequestRow) == 0
    assert _count(observe, AuditEventRow) == 0
    observe.close()

    _create(sess, store, agent)
    assert auth_spy == ["p1_03a_create"]
    assert_session_txn_closed(sess)


def test_every_live_operation_refuses_an_open_transaction(env, auth_spy):
    _engine, _factory, sess, store = env
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    owner = issue_gate_bearer(sess, store, tenant="A", role="owner")
    _create(sess, store, agent)
    command = simulated_approve_command(sess)
    auth_spy.clear()

    operations = (
        lambda: _create(sess, store, agent),
        lambda: decide_live(sess, store, owner, command),
        lambda: _run(execute_live, sess, store, agent),
        lambda: _run(replay_live, sess, store, agent),
        lambda: revoke_live(sess, store, owner, APPROVAL_A_ID),
    )
    sess.begin()
    for operation in operations:
        with pytest.raises(OpenTransactionDenied):
            operation()
    sess.rollback()

    assert auth_spy == []
    with read_only_scope(sess):
        row = get_approval_row(sess, APPROVAL_A_ID)
        assert (row.status, row.revoked, row.consumed) == ("WAIT_OWNER", False, False)
    assert count_artifacts(sess) == 0


def test_refusal_keeps_uncommitted_caller_work(env):
    """Denial must neither commit nor roll back what the caller already wrote."""
    _engine, _factory, sess, store = env
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    sess.connection().exec_driver_sql("CREATE TABLE caller_work (id INTEGER)")
    sess.connection().exec_driver_sql("INSERT INTO caller_work VALUES (1)")
    with pytest.raises(OpenTransactionDenied):
        _create(sess, store, agent)
    assert sess.execute(text("SELECT count(*) FROM caller_work")).scalar_one() == 1
    sess.rollback()
    assert sess.execute(text("SELECT count(*) FROM caller_work")).scalar_one() == 0


def test_raw_dbapi_transaction_on_shared_connection_refused(env, auth_spy):
    """Session looks idle, but its DBAPI connection is already in a transaction."""
    engine, _factory, sess, store = env
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    dbapi = engine.pool.connection.dbapi_connection
    dbapi.execute("BEGIN IMMEDIATE")
    assert not sess.in_transaction()
    with pytest.raises(OpenTransactionDenied):
        _create(sess, store, agent)
    assert auth_spy == []
    assert dbapi.in_transaction, "a foreign DBAPI transaction must survive the refusal"
    dbapi.rollback()


def test_session_bound_to_open_connection_refused(env, auth_spy):
    engine, factory, sess, store = env
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    with engine.connect() as conn:
        conn.begin()
        bound = factory(bind=conn)
        with pytest.raises(OpenTransactionDenied):
            _create(bound, store, agent)
        assert conn.in_transaction()
        bound.close()
    assert auth_spy == []


def test_sqlite_tx_is_checked_on_bound_connection_dbapi(env):
    engine, factory, sess, store = env
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    with engine.connect() as conn:
        dbapi = conn.connection.dbapi_connection
        dbapi.execute("BEGIN")
        bound = factory(bind=conn)
        with pytest.raises(OpenTransactionDenied):
            _create(bound, store, agent)
        assert dbapi.in_transaction
        dbapi.rollback()
        bound.close()
