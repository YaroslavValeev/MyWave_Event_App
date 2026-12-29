"""Transaction boundary owned by inbox ingestion.

A quarantine must outlive whatever the caller does after the denial, and the
shared in-memory connection rules out a second, independent transaction. So the
boundary owns the only transaction: it refuses to join uncommitted caller work
and has already committed by the time the caller sees an exception.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.engine import Connection
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.p1_04_integration_contracts.errors import OpenCallerTransaction


def _assert_no_uncommitted_work(session: Session) -> None:
    if session.new or session.dirty or session.deleted or session.in_nested_transaction():
        raise OpenCallerTransaction("caller session has uncommitted changes")
    bind = session.get_bind()
    if isinstance(bind, Connection):
        if bind.in_transaction():
            raise OpenCallerTransaction("caller connection has an open transaction")
        dbapi = bind.connection.dbapi_connection
    elif session.in_transaction():
        dbapi = session.connection().connection.dbapi_connection
    elif isinstance(bind.pool, StaticPool):
        # Shared by every session of the engine, so another one may be mid-write.
        dbapi = bind.pool.connection.dbapi_connection
    else:
        return
    if dbapi.in_transaction:
        raise OpenCallerTransaction("caller has an uncommitted database transaction")


@contextmanager
def inbox_transaction(session: Session) -> Iterator[None]:
    """``BEGIN IMMEDIATE`` … commit, or roll back if the body raises.

    A caller transaction that has only read is released: nothing can be lost.
    """
    _assert_no_uncommitted_work(session)
    session.rollback()
    try:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    except OperationalError:
        session.rollback()
        raise
    committed = False
    try:
        yield
        session.commit()
        committed = True
    finally:
        if not committed:
            session.rollback()
