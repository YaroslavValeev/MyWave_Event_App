"""Фабрика изолированного FastAPI-приложения P1-05 (не подключается к main)."""

from __future__ import annotations

import threading
from typing import Any

from fastapi import Depends, FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session, sessionmaker

from app.m02_test.principal import (
    AuthenticationError,
    SessionStore,
    SyntheticPrincipal,
    issue_principal_session,
)
from app.m02_test.seed import user_ref
from app.m02_test.authz import AuthzDenied, find_active_membership
from app.p1_05_organizer_brief.catalogs import public_catalogs
from app.p1_05_organizer_brief.constants import (
    ORG_A,
    ORG_A2,
    ORG_B,
    ORG_LABELS,
    TEST_ACCOUNTS,
)
from app.p1_05_organizer_brief.db import create_p1_05_engine, init_p1_05_db, make_session_factory
from app.p1_05_organizer_brief.errors import AccessForbidden, BriefNotFound, P105Error
from app.p1_05_organizer_brief.p1_04_adapter import exchange_single_discipline
from app.p1_05_organizer_brief.schemas import (
    ApprovalRequestIn,
    BriefCreateIn,
    BriefSaveIn,
    ExchangeIn,
    PreviewAckIn,
    SessionLoginIn,
    SwitchOrgIn,
)
from app.p1_05_organizer_brief.seed import fixture_content, seed_p1_05_contour
from app.p1_05_organizer_brief import store as brief_store
from app.p1_05_organizer_brief.models import BriefRevisionRow, BriefRow

_bearer = HTTPBearer(auto_error=False)


def create_p1_05_test_app() -> FastAPI:
    engine = create_p1_05_engine()
    init_p1_05_db(engine)
    factory = make_session_factory(engine)
    session_store = SessionStore()
    write_lock = threading.Lock()

    with factory() as session:
        seed_p1_05_contour(session)
        session.commit()

    app = FastAPI(title="P1-05 Organizer Brief (isolated test)", version="0.1.0-draft")
    app.state.engine = engine
    app.state.session_factory = factory
    app.state.session_store = session_store
    app.state.write_lock = write_lock

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:3000",
            "http://localhost:3000",
            "http://127.0.0.1:3005",
            "http://localhost:3005",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["ETag"],
    )

    def db_session() -> Session:
        return factory()

    def current_principal(
        credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    ) -> SyntheticPrincipal:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise AuthenticationError()
        principal = session_store.get(credentials.credentials)
        if principal is None:
            raise AuthenticationError("invalid_session", "unknown, expired, or revoked session token")
        return principal

    @app.exception_handler(P105Error)
    async def p105_error_handler(_request: Request, exc: P105Error) -> JSONResponse:
        body: dict[str, Any] = {"code": exc.code, "message": exc.message}
        if exc.details:
            body["details"] = exc.details
        return JSONResponse(status_code=exc.status, content=body)

    @app.exception_handler(AuthenticationError)
    async def auth_error_handler(_request: Request, exc: AuthenticationError) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={"code": exc.code, "message": exc.message},
        )

    @app.get("/p1-05/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "contour": "p1-05", "mode": "isolated-test"}

    @app.get("/p1-05/catalogs")
    def catalogs() -> dict[str, Any]:
        return public_catalogs()

    @app.post("/p1-05/session")
    def login(body: SessionLoginIn) -> dict[str, Any]:
        account = TEST_ACCOUNTS.get(body.account_key)
        if account is None:
            raise AuthenticationError("authentication_failed", "unknown test account")
        with write_lock:
            session = factory()
            try:
                token, principal = issue_principal_session(
                    session,
                    session_store,
                    actor_payload=user_ref(
                        account["issuer"], account["tenant_id"], account["local_id"]
                    ).as_dict(),
                    credential=account["credential"],
                )
                session.commit()
            finally:
                session.close()
        return {
            "access_token": token,
            "token_type": "bearer",
            "account_key": body.account_key,
            "label_ru": account["label"],
            "organization": {
                "issuer": principal.organization_issuer,
                "local_id": principal.organization_local_id,
                "tenant_id": principal.tenant_id,
                "label_ru": ORG_LABELS.get(
                    (
                        principal.organization_issuer,
                        principal.organization_local_id,
                        principal.tenant_id,
                    ),
                    "",
                ),
            },
            "actor_local_id": principal.actor.normalized_local_id(),
        }

    @app.delete("/p1-05/session")
    def logout(
        credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    ) -> dict[str, str]:
        if credentials and credentials.credentials:
            session_store.revoke(credentials.credentials)
        return {"status": "revoked"}

    @app.get("/p1-05/context")
    def context(principal: SyntheticPrincipal = Depends(current_principal)) -> dict[str, Any]:
        session = factory()
        try:
            brief_store.require_organizer(session, principal)
            memberships = []
            for key, label in ORG_LABELS.items():
                issuer, local_id, tenant_id = key
                confirmed = False
                try:
                    find_active_membership(
                        session,
                        principal.actor,
                        organization_tenant_id=tenant_id,
                        organization_issuer=issuer,
                        organization_local_id=local_id,
                    )
                    confirmed = True
                except AuthzDenied:
                    confirmed = False
                # Для чужого tenant не показываем как «доступно», даже если False.
                current = (
                    issuer == principal.organization_issuer
                    and local_id == principal.organization_local_id
                    and tenant_id == principal.tenant_id
                )
                if confirmed or current:
                    memberships.append(
                        {
                            "organization_issuer": issuer,
                            "organization_local_id": local_id,
                            "organization_tenant_id": tenant_id,
                            "label_ru": label,
                            "membership_confirmed": confirmed,
                            "current": current,
                        }
                    )
            # Beta без membership у alpha-пользователя не предлагаем.
            return {
                "role_ru": "Организатор",
                "organization": {
                    "issuer": principal.organization_issuer,
                    "local_id": principal.organization_local_id,
                    "tenant_id": principal.tenant_id,
                    "label_ru": ORG_LABELS.get(
                        (
                            principal.organization_issuer,
                            principal.organization_local_id,
                            principal.tenant_id,
                        ),
                        "",
                    ),
                },
                "memberships": memberships,
                "fixture_hint": "POST /p1-05/briefs/seed-fixture",
            }
        finally:
            session.close()

    @app.post("/p1-05/session/switch-organization")
    def switch_org(
        body: SwitchOrgIn,
        credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
        principal: SyntheticPrincipal = Depends(current_principal),
    ) -> dict[str, Any]:
        with write_lock:
            session = factory()
            try:
                find_active_membership(
                    session,
                    principal.actor,
                    organization_tenant_id=body.organization_tenant_id,
                    organization_issuer=body.organization_issuer,
                    organization_local_id=body.organization_local_id,
                )
                # Новая сессия с той же учёткой, но membership у issue_principal_session
                # берёт ПЕРВУЮ active membership — поэтому выдаём вручную.
                from app.m02_test.principal import SyntheticPrincipal as SP

                new_principal = SP(
                    actor=principal.actor,
                    tenant_id=body.organization_tenant_id,
                    organization_issuer=body.organization_issuer,
                    organization_local_id=body.organization_local_id,
                )
                brief_store.require_organizer(session, new_principal)
                if credentials and credentials.credentials:
                    session_store.revoke(credentials.credentials)
                token = session_store.issue(new_principal)
                session.commit()
            except AuthzDenied as exc:
                raise AccessForbidden(
                    "Членство в этой организации не подтверждено."
                ) from exc
            finally:
                session.close()
        return {
            "access_token": token,
            "token_type": "bearer",
            "organization": {
                "issuer": body.organization_issuer,
                "local_id": body.organization_local_id,
                "tenant_id": body.organization_tenant_id,
                "label_ru": ORG_LABELS.get(
                    (
                        body.organization_issuer,
                        body.organization_local_id,
                        body.organization_tenant_id,
                    ),
                    "",
                ),
            },
        }

    def _respond(payload: dict[str, Any]) -> JSONResponse:
        headers = {}
        if "etag" in payload:
            headers["ETag"] = payload["etag"]
        return JSONResponse(payload, headers=headers)

    @app.get("/p1-05/briefs")
    def list_briefs(principal: SyntheticPrincipal = Depends(current_principal)) -> dict[str, Any]:
        session = factory()
        try:
            return {"items": brief_store.list_briefs(session, principal)}
        finally:
            session.close()

    @app.post("/p1-05/briefs")
    def create_brief(
        body: BriefCreateIn | None = None,
        principal: SyntheticPrincipal = Depends(current_principal),
    ) -> JSONResponse:
        with write_lock:
            session = factory()
            try:
                payload = brief_store.create_brief(
                    session, principal, content=None if body is None else body.content
                )
                session.commit()
                return _respond(payload)
            finally:
                session.close()

    @app.post("/p1-05/briefs/seed-fixture")
    def seed_fixture_brief(
        principal: SyntheticPrincipal = Depends(current_principal),
        multi: bool = True,
    ) -> JSONResponse:
        with write_lock:
            session = factory()
            try:
                payload = brief_store.create_brief(
                    session, principal, content=fixture_content(multi=multi)
                )
                session.commit()
                return _respond(payload)
            finally:
                session.close()

    @app.get("/p1-05/briefs/{brief_id}")
    def get_brief(
        brief_id: str, principal: SyntheticPrincipal = Depends(current_principal)
    ) -> JSONResponse:
        session = factory()
        try:
            return _respond(brief_store.get_brief(session, principal, brief_id))
        finally:
            session.close()

    @app.put("/p1-05/briefs/{brief_id}")
    def save_brief(
        brief_id: str,
        body: BriefSaveIn,
        principal: SyntheticPrincipal = Depends(current_principal),
        if_match: str | None = Header(default=None, alias="If-Match"),
    ) -> JSONResponse:
        with write_lock:
            session = factory()
            try:
                payload = brief_store.save_brief(
                    session,
                    principal,
                    brief_id,
                    expected_version=body.expected_version,
                    content=body.content,
                    if_match=if_match,
                )
                session.commit()
                return _respond(payload)
            finally:
                session.close()

    @app.post("/p1-05/briefs/{brief_id}/preview-ack")
    def preview_ack(
        brief_id: str,
        body: PreviewAckIn,
        principal: SyntheticPrincipal = Depends(current_principal),
    ) -> JSONResponse:
        with write_lock:
            session = factory()
            try:
                payload = brief_store.ack_previews(
                    session,
                    principal,
                    brief_id,
                    revision_id=body.revision_id,
                    readiness_fingerprint=body.readiness_fingerprint,
                )
                session.commit()
                return _respond(payload)
            finally:
                session.close()

    @app.post("/p1-05/briefs/{brief_id}/approval-request")
    def approval_request(
        brief_id: str,
        body: ApprovalRequestIn,
        principal: SyntheticPrincipal = Depends(current_principal),
    ) -> JSONResponse:
        with write_lock:
            session = factory()
            try:
                payload = brief_store.request_approval(
                    session,
                    principal,
                    brief_id,
                    revision_id=body.revision_id,
                    readiness_fingerprint=body.readiness_fingerprint,
                )
                session.commit()
                return _respond(payload)
            finally:
                session.close()

    @app.post("/p1-05/briefs/{brief_id}/p1-04-exchange")
    def p104_exchange(
        brief_id: str,
        body: ExchangeIn,
        principal: SyntheticPrincipal = Depends(current_principal),
    ) -> dict[str, Any]:
        with write_lock:
            session = factory()
            try:
                brief_store.require_organizer(session, principal)
                brief = session.get(BriefRow, brief_id)
                if brief is None:
                    raise BriefNotFound()
                if (
                    brief.tenant_id != principal.tenant_id
                    or brief.organization_local_id != principal.organization_local_id
                ):
                    raise BriefNotFound()
                revision = session.get(BriefRevisionRow, body.revision_id)
                if revision is None or revision.brief_id != brief_id:
                    raise BriefNotFound()
                result = exchange_single_discipline(
                    session,
                    brief=brief,
                    revision=revision,
                    program_item_id=body.program_item_id,
                    principal_tenant_id=principal.tenant_id,
                )
                return result
            finally:
                session.close()

    return app


def main() -> None:
    import uvicorn

    uvicorn.run(create_p1_05_test_app(), host="127.0.0.1", port=8105, log_level="info")


if __name__ == "__main__":
    main()
