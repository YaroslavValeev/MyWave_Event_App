"""P1-03a revoke races over SEPARATE SQLite connections (shared-cache memory DB).

``_WRITE_LOCK`` is an RLock, so a second operation issued by the SAME thread
passes straight through it. Whatever refuses that operation is therefore the
database lock between two real connections, not the Python lock.
"""

from __future__ import annotations

import contextlib
import threading
import time
import uuid

import pytest
from sqlalchemy.exc import OperationalError

from app.p1_03_legal_profile.constants import CONSENT_ID_A, CONSENT_VERSION_A
from app.p1_03_legal_profile.fixtures import scope_a as legal_scope_a
from app.p1_03_legal_profile.store import revoke_consent
from app.p1_03a_approval_gate import store as gate_store
from app.p1_03a_approval_gate.constants import APPROVAL_A_ID
from app.p1_03a_approval_gate.db import (
    UnsafeDatabaseUrlError,
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
    validate_p1_03a_database_url,
)
from app.p1_03a_approval_gate.errors import (
    ApprovalRevoked,
    ConsentDenied,
    GateDeniedError,
)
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
from app.p1_03a_approval_gate.store import (
    assert_session_txn_closed,
    count_artifacts,
    get_approval_row,
    read_only_scope,
    run_in_controlled_transaction,
)

KEY = "p1-03a-idem-two-conn"


def _shared_url(name: str | None = None) -> str:
    name = name or f"p1-03a-{uuid.uuid4().hex}"
    return f"sqlite:///file:{name}?mode=memory&cache=shared&uri=true"


@pytest.fixture()
def env():
    engine = create_p1_03a_engine(_shared_url())
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    executor, revoker = factory(), factory()
    prepare_gate_session(executor)
    executor.commit()
    store = new_session_store()
    agent = issue_gate_bearer(executor, store, tenant="A", role="agent")
    owner = issue_gate_bearer(executor, store, tenant="A", role="owner")
    create_approval_live(
        executor, store, agent, make_approval_request(), m02_org_ref=m02_org_ref_a()
    )
    decide_live(executor, store, owner, simulated_approve_command(executor))
    try:
        yield factory, executor, revoker, store, agent, owner
    finally:
        executor.close()
        revoker.close()
        engine.dispose()


def _run(fn, sess, store, agent, **kwargs):
    return fn(
        sess,
        store,
        agent,
        APPROVAL_A_ID,
        idempotency_key=KEY,
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
        **kwargs,
    )


def _revoke_approval(sess, store, owner):
    revoke_live(sess, store, owner, APPROVAL_A_ID)


def _revoke_consent(sess, store, owner):
    run_in_controlled_transaction(
        sess,
        lambda: revoke_consent(
            sess, CONSENT_ID_A, CONSENT_VERSION_A, scope=legal_scope_a()
        ),
    )


REVOKES = pytest.mark.parametrize(
    ("revoke", "denied"),
    [(_revoke_approval, ApprovalRevoked), (_revoke_consent, ConsentDenied)],
    ids=["approval", "consent"],
)


def _state(factory):
    observe = factory()
    try:
        row = get_approval_row(observe, APPROVAL_A_ID)
        return row.consumed, row.executed, count_artifacts(observe, APPROVAL_A_ID)
    finally:
        observe.close()


def test_sessions_use_distinct_dbapi_connections(env):
    _factory, executor, revoker, *_ = env
    first = executor.connection().connection.dbapi_connection
    second = revoker.connection().connection.dbapi_connection
    assert first is not second


@REVOKES
def test_revoke_commits_first_then_execute_refused(env, revoke, denied):
    factory, executor, revoker, store, agent, owner = env
    blocked: list[type] = []
    real_complete = gate_store.complete_controlled_transaction

    def execute_while_revoke_is_uncommitted(session, *, commit):
        if session is revoker and commit and not blocked:
            revoker.flush()
            with pytest.raises(OperationalError, match="locked") as excinfo:
                _run(execute_live, executor, store, agent)
            blocked.append(type(excinfo.value))
        real_complete(session, commit=commit)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            gate_store, "complete_controlled_transaction", execute_while_revoke_is_uncommitted
        )
        revoke(revoker, store, owner)

    assert blocked == [OperationalError]
    assert_session_txn_closed(executor)
    with pytest.raises(denied):
        _run(execute_live, executor, store, agent)
    assert _state(factory) == (False, False, 0)


@REVOKES
def test_execute_commits_first_then_revoke_keeps_artifact_consistent(env, revoke, denied):
    factory, executor, revoker, store, agent, owner = env
    blocked: list[type] = []

    def revoke_while_execute_is_uncommitted():
        with pytest.raises(OperationalError, match="locked") as excinfo:
            revoke(revoker, store, owner)
        blocked.append(type(excinfo.value))

    result = _run(
        execute_live,
        executor,
        store,
        agent,
        fail_mid_execution=revoke_while_execute_is_uncommitted,
    )
    assert blocked == [OperationalError]
    assert_session_txn_closed(revoker)
    assert _state(factory) == (True, True, 1)

    revoke(revoker, store, owner)
    with pytest.raises(denied):
        _run(replay_live, executor, store, agent)
    assert result.replayed is False
    assert _state(factory) == (True, True, 1)


@REVOKES
def test_threaded_race_without_python_lock_stays_consistent(env, revoke, denied, monkeypatch):
    """With the Python lock removed only SQLite arbitrates between connections."""
    factory, _executor, _revoker, store, agent, owner = env
    monkeypatch.setattr(gate_store, "_WRITE_LOCK", contextlib.nullcontext())
    barrier = threading.Barrier(2)
    outcomes: dict[str, str] = {}

    def attempt(label, operation):
        local = factory()
        try:
            barrier.wait(timeout=5)
            give_up_at = time.monotonic() + 20
            while time.monotonic() < give_up_at:
                try:
                    operation(local)
                    outcomes[label] = "committed"
                    return
                except OperationalError:
                    time.sleep(0.001)
                except GateDeniedError as exc:
                    outcomes[label] = type(exc).__name__
                    return
            outcomes[label] = "starved"
        finally:
            local.close()

    threads = [
        threading.Thread(
            target=attempt, args=("execute", lambda s: _run(execute_live, s, store, agent))
        ),
        threading.Thread(target=attempt, args=("revoke", lambda s: revoke(s, store, owner))),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert outcomes["revoke"] == "committed"
    assert outcomes["execute"] in {"committed", denied.__name__}
    expected = (True, True, 1) if outcomes["execute"] == "committed" else (False, False, 0)
    assert _state(factory) == expected


def test_begin_failure_leaves_no_open_transaction(env):
    _factory, executor, revoker, store, agent, _owner = env
    revoker.connection().exec_driver_sql("BEGIN IMMEDIATE")
    with pytest.raises(OperationalError):
        _run(execute_live, executor, store, agent)
    assert_session_txn_closed(executor)
    revoker.rollback()
    with read_only_scope(executor):
        assert get_approval_row(executor, APPROVAL_A_ID).consumed is False
    assert _run(execute_live, executor, store, agent).replayed is False


def test_shared_memory_db_disappears_with_its_engine():
    url = _shared_url()
    engine = create_p1_03a_engine(url)
    init_p1_03a_integration_db(engine)
    engine.dispose()
    again = create_p1_03a_engine(url)
    with again.connect() as conn:
        tables = conn.exec_driver_sql("SELECT count(*) FROM sqlite_master").scalar_one()
    again.dispose()
    assert tables == 0


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///file:prod?mode=memory&cache=shared&uri=true",
        "sqlite:///file:p1-03a-x",
        "sqlite:///file:p1-03a-x?mode=rwc&cache=shared&uri=true",
        "sqlite:///file:p1-03a-x?mode=memory&cache=shared",
        "sqlite:///file:p1-03a-x?cache=shared&mode=memory&uri=true",
        "sqlite:///file:p1-03a-x?mode=memory&cache=shared&uri=true&vfs=unix",
        "sqlite:///file:p1-03a-x?mode=memory&cache=shared&uri=true&mode=rwc",
        "sqlite:///file:p1-03a-../prod?mode=memory&cache=shared&uri=true",
        "sqlite:///file:/tmp/p1-03a-x?mode=memory&cache=shared&uri=true",
        "sqlite:///file:p1-03a-X?mode=memory&cache=shared&uri=true",
        "sqlite:///file:p1-03a-?mode=memory&cache=shared&uri=true",
        "sqlite:///file:p1-03a-x%2Fy?mode=memory&cache=shared&uri=true",
        "postgresql://p1-03a-x?mode=memory&cache=shared&uri=true",
    ],
)
def test_shared_memory_allowlist_rejects_lookalikes(url):
    with pytest.raises(UnsafeDatabaseUrlError):
        validate_p1_03a_database_url(url)
