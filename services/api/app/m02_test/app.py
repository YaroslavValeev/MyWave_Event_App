"""Standalone FastAPI application for M02-TEST HTTP-level checks.

Not imported by ``app.main`` and not mounted on the production/staging app.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.errors import http_exception_handler, validation_exception_handler
from app.m02_test.db import create_m02_test_engine, init_m02_test_db, make_session_factory
from app.m02_test.principal import AuthenticationError, SessionStore
from app.m02_test.router import authentication_error_handler, router
from app.m02_test.seed import seed_m02_test_contour


@asynccontextmanager
async def lifespan(application: FastAPI):
    engine = application.state.engine
    init_m02_test_db(engine)
    factory = application.state.session_factory
    session = factory()
    try:
        seed_m02_test_contour(session)
        session.commit()
    finally:
        session.close()
    yield


def create_m02_test_app(*, database_url: str = "sqlite:///:memory:") -> FastAPI:
    engine = create_m02_test_engine(database_url)
    session_factory = make_session_factory(engine)

    application = FastAPI(
        title="M02-TEST Contour",
        version="0.2.0",
        lifespan=lifespan,
    )
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.session_store = SessionStore()
    application.add_exception_handler(StarletteHTTPException, http_exception_handler)
    application.add_exception_handler(RequestValidationError, validation_exception_handler)
    application.add_exception_handler(AuthenticationError, authentication_error_handler)
    application.include_router(router)
    return application
