"""P1-01 M02-TEST: JSON schema files and TypedRef validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.m02_test.constants import ENTITY_TYPES
from app.m02_test.typed_ref import BareIdError, TypedRef, parse_typed_ref, reject_bare_id

SCHEMA_DIR = (
    Path(__file__).resolve().parents[3] / "packages" / "shared-schema" / "m02-test"
)

SCHEMA_FILES = [
    "entity-ids.schema.json",
    "typed-ref.schema.json",
    "id-mapping.schema.json",
    "organization-tenant.schema.json",
    "access-control.schema.json",
]


def _load(name: str) -> dict:
    path = SCHEMA_DIR / name
    assert path.is_file(), f"missing schema: {path}"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def test_schema_files_are_valid_json_and_declare_draft():
    for name in SCHEMA_FILES:
        data = _load(name)
        assert "$schema" in data
        assert "json-schema.org" in data["$schema"]
        assert data.get("$id") or data.get("title")


def test_entity_types_cover_required_ids():
    data = _load("entity-ids.schema.json")
    enum = data["definitions"]["EntityType"]["enum"]
    for required in ENTITY_TYPES:
        assert required in enum
    # Distinct concepts: org vs tenant, person vs user, event vs calendar.
    assert "organization_id" in enum and "tenant_id" in enum
    assert "person_id" in enum and "user_id" in enum
    assert "event_id" in enum and "calendar_event_id" in enum


def test_typed_ref_schema_requires_four_fields():
    data = _load("typed-ref.schema.json")
    required = set(data["required"])
    assert required == {"issuer", "entity_type", "local_id", "tenant_id"}


def test_id_mapping_schema_has_link_metadata():
    data = _load("id-mapping.schema.json")
    props = data["definitions"]["IdMappingRecord"]["properties"]
    for key in ("link_status", "confirmed_by", "confirmed_at", "target"):
        assert key in props
    assert set(data["definitions"]["LinkStatus"]["enum"]) >= {
        "pending",
        "confirmed",
        "rejected",
        "revoked",
    }


def test_organization_tenant_link_is_explicit():
    data = _load("organization-tenant.schema.json")
    link = data["definitions"]["OrganizationTenantLink"]
    assert "organization_issuer" in link["properties"]
    assert "tenant_id" in link["properties"]
    collision = data["definitions"]["CollisionFixture"]["properties"]
    assert collision["org_a"]["properties"]["local_id"]["const"] == 7
    assert collision["org_b"]["properties"]["local_id"]["const"] == 7


def test_access_control_schemas_include_validity_window():
    data = _load("access-control.schema.json")
    for name in ("Membership", "EventRole", "Authority"):
        props = data["definitions"][name]["properties"]
        assert "valid_from" in props or name == "EventRole"
        assert "valid_to" in props
    assert "basis" in data["definitions"]["Authority"]["properties"]


def test_typed_ref_accepts_complete_ref():
    ref = parse_typed_ref(
        {
            "issuer": "m02-test-issuer-a",
            "entity_type": "user_id",
            "local_id": 7,
            "tenant_id": "m02-test-tenant-a",
        }
    )
    assert ref.normalized_local_id() == "7"
    assert ref.key()[0] == "m02-test-issuer-a"


def test_typed_ref_rejects_unknown_entity_type():
    with pytest.raises(ValidationError):
        TypedRef(
            issuer="x",
            entity_type="unknown_id",
            local_id=1,
            tenant_id="t",
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"user_id": 7},
        {"local_id": 7},
        {"id": 7},
        {"entity_type": "user_id", "local_id": 7},
        {"issuer": "a", "entity_type": "user_id", "local_id": 7},
        {"tenant_id": "t", "entity_type": "user_id", "local_id": 7},
    ],
)
def test_bare_ids_rejected(payload):
    with pytest.raises(BareIdError):
        reject_bare_id(payload)
    with pytest.raises(BareIdError):
        parse_typed_ref(payload)


def test_instance_matches_typed_ref_required_shape():
    """Lightweight instance check without external jsonschema dependency."""
    schema = _load("typed-ref.schema.json")
    instance = {
        "issuer": "m02-test-issuer-a",
        "entity_type": "organization_id",
        "local_id": 7,
        "tenant_id": "m02-test-tenant-a",
    }
    for key in schema["required"]:
        assert key in instance
    assert instance["entity_type"] in ENTITY_TYPES
