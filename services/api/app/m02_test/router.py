"""Standalone test-only FastAPI router for M02-TEST (not mounted on main app).

P1-02: all protected endpoints require a server-issued Bearer principal.
Client-supplied ``actor`` / ``requester_tenant_id`` are ignored.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.m02_test.authz import (
    AuthzDenied,
    authorize_resolve_mapping,
    authorize_resource_read,
)
from app.m02_test.constants import COLLIDING_LOCAL_ID, EVENT_ID, ISSUER_A, ISSUER_B, TENANT_A, TENANT_B
from app.m02_test.models import OrganizationRow
from app.m02_test.principal import (
    AuthenticationError,
    SyntheticPrincipal,
    get_session_store,
    issue_principal_session,
    require_principal,
)
from app.m02_test.resolution import (
    MappingNotFoundError,
    MappingStatusError,
    PersonIdProtectionError,
    TenantScopeError,
    expose_person_id,
    resolve_mapping,
)
from app.m02_test.schemas import (
    ResolveRequest,
    ResolveResponse,
    ResourceReadRequest,
    ResourceReadResponse,
    SessionIssueRequest,
    SessionIssueResponse,
)
from app.m02_test.typed_ref import BareIdError, TypedRef


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message}},
    )


def get_m02_session(request: Request):
    factory = request.app.state.session_factory
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


router = APIRouter(prefix="/m02-test", tags=["m02-test"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "contour": "M02-TEST", "event_id": EVENT_ID}


@router.post("/auth/session", response_model=None)
def issue_session(
    body: SessionIssueRequest,
    request: Request,
    session: Session = Depends(get_m02_session),
) -> SessionIssueResponse | JSONResponse:
    """Issue a session only with TypedRef + possession credential."""
    store = get_session_store(request)
    try:
        token, principal = issue_principal_session(
            session,
            store,
            actor_payload=body.actor,
            credential=body.credential,
        )
    except BareIdError as exc:
        return _error(400, "bare_id_rejected", str(exc))
    except AuthenticationError as exc:
        return _error(401, exc.code, exc.message)
    except Exception as exc:  # ValidationError etc.
        return _error(400, "invalid_typed_ref", str(exc))

    return SessionIssueResponse(
        access_token=token,
        actor=principal.actor,
        tenant_id=principal.tenant_id,
    )


@router.get("/orgs/collision")
def org_collision(session: Session = Depends(get_m02_session)) -> dict[str, Any]:
    """Show Org A and Org B both with local_id=7 as distinct TypedRefs."""
    rows = (
        session.query(OrganizationRow)
        .filter(OrganizationRow.local_id == str(COLLIDING_LOCAL_ID))
        .all()
    )
    tenant_by_issuer = {ISSUER_A: TENANT_A, ISSUER_B: TENANT_B}
    refs = []
    for row in rows:
        refs.append(
            TypedRef(
                issuer=row.issuer,
                entity_type="organization_id",
                local_id=row.local_id,
                tenant_id=tenant_by_issuer[row.issuer],
            ).as_dict()
        )
    return {
        "colliding_local_id": COLLIDING_LOCAL_ID,
        "count": len(refs),
        "typed_refs": refs,
        "note": "Same local_id does not imply same organization",
    }


@router.post("/resolve", response_model=None)
def resolve_id(
    body: ResolveRequest,
    principal: Annotated[SyntheticPrincipal, Depends(require_principal)],
    session: Session = Depends(get_m02_session),
) -> ResolveResponse | JSONResponse:
    # NOTE: body.actor / body.requester_tenant_id are intentionally ignored.
    # Tenant and actor are taken exclusively from the server-issued principal.
    try:
        authorize_resolve_mapping(session, principal)
        result = resolve_mapping(
            session,
            source=body.source,
            requester_tenant_id=principal.tenant_id,
            require_confirmed=True,
        )
    except AuthenticationError as exc:
        return _error(401, exc.code, exc.message)
    except AuthzDenied as exc:
        return _error(403, exc.code, exc.message)
    except BareIdError as exc:
        return _error(400, "bare_id_rejected", str(exc))
    except TenantScopeError as exc:
        return _error(403, exc.code, exc.message)
    except MappingStatusError as exc:
        return _error(403, exc.code, exc.message)
    except MappingNotFoundError as exc:
        return _error(404, exc.code, exc.message)

    involves_person = (
        result.target.entity_type == "person_id" or result.source.entity_type == "person_id"
    )
    person: TypedRef | None = None
    if involves_person:
        try:
            person = expose_person_id(result)
        except PersonIdProtectionError as exc:
            return _error(403, exc.code, exc.message)

    return ResolveResponse(
        source=result.source,
        target=result.target,
        link_status=result.link_status,
        confirmed_by=result.confirmed_by,
        confirmed_at=result.confirmed_at,
        person_id=person if person and person.entity_type == "person_id" else None,
    )


@router.post("/resources/read", response_model=None)
def read_resource(
    body: ResourceReadRequest,
    principal: Annotated[SyntheticPrincipal, Depends(require_principal)],
    session: Session = Depends(get_m02_session),
) -> ResourceReadResponse | JSONResponse:
    # NOTE: body.actor is intentionally ignored (impersonation surface for negatives).
    try:
        resource = authorize_resource_read(
            session,
            principal=principal,
            resource_local_id=body.resource_local_id,
            resource_tenant_hint=body.resource_tenant_id,
            event_id=body.event_id,
        )
    except AuthenticationError as exc:
        return _error(401, exc.code, exc.message)
    except AuthzDenied as exc:
        # Preserve uniform access_denied; other authz codes stay specific.
        return _error(403, exc.code, exc.message)
    except BareIdError as exc:
        return _error(400, "bare_id_rejected", str(exc))

    return ResourceReadResponse(
        issuer=resource.issuer,
        entity_type=resource.entity_type,
        local_id=resource.local_id,
        tenant_id=resource.tenant_id,
        title=resource.title,
        event_id=resource.event_id,
    )


# Exception handler hook for AuthenticationError raised from Depends().
# FastAPI converts dependency exceptions unless we register a handler on the app.
def authentication_error_handler(_request: Request, exc: AuthenticationError) -> JSONResponse:
    return _error(401, exc.code, exc.message)
