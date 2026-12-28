"""P1-02 M02-TEST: JSON schema ↔ Pydantic parity and TypedRef validation."""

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


def _schema_local_id_def() -> dict:
    return _load("entity-ids.schema.json")["definitions"]["LocalId"]


def _schema_accepts_local_id_type(value) -> bool:
    """Lightweight JSON Schema type check without external jsonschema dep."""
    local = _schema_local_id_def()
    options = local["oneOf"]
    for opt in options:
        t = opt["type"]
        if t == "string" and isinstance(value, str) and not isinstance(value, bool):
            mn = opt.get("minLength", 0)
            mx = opt.get("maxLength", 10**9)
            if mn <= len(value) <= mx:
                return True
        if t == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
    return False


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
            issuer="m02-test-issuer-a",
            entity_type="unknown_id",
            local_id=1,
            tenant_id="m02-test-tenant-a",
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
    assert _schema_accepts_local_id_type(instance["local_id"])


# --- P1-02 parity negatives -------------------------------------------------


@pytest.mark.parametrize("bad_local", [True, False])
def test_bool_local_id_rejected_by_pydantic(bad_local):
    """Python bool is a subclass of int — must NOT coerce True→1."""
    with pytest.raises(ValidationError):
        TypedRef(
            issuer="m02-test-issuer-a",
            entity_type="user_id",
            local_id=bad_local,
            tenant_id="m02-test-tenant-a",
        )
    # JSON Schema type:integer also rejects JSON true/false.
    assert not _schema_accepts_local_id_type(bad_local)


def test_local_id_max_length_128_enforced():
    too_long = "x" * 129
    assert len(too_long) == 129
    with pytest.raises(ValidationError):
        TypedRef(
            issuer="m02-test-issuer-a",
            entity_type="user_id",
            local_id=too_long,
            tenant_id="m02-test-tenant-a",
        )
    assert not _schema_accepts_local_id_type(too_long)
    ok = "y" * 128
    ref = TypedRef(
        issuer="m02-test-issuer-a",
        entity_type="user_id",
        local_id=ok,
        tenant_id="m02-test-tenant-a",
    )
    assert ref.normalized_local_id() == ok
    assert _schema_accepts_local_id_type(ok)


def test_int7_and_str7_explicit_canonical_key():
    """Documented policy: int 7 and str \"7\" share one canonical lookup key."""
    a = TypedRef(
        issuer="m02-test-issuer-a",
        entity_type="organization_id",
        local_id=7,
        tenant_id="m02-test-tenant-a",
    )
    b = TypedRef(
        issuer="m02-test-issuer-a",
        entity_type="organization_id",
        local_id="7",
        tenant_id="m02-test-tenant-a",
    )
    assert a.normalized_local_id() == b.normalized_local_id() == "7"
    assert a.key() == b.key()
    # Type on the model is preserved:
    assert isinstance(a.local_id, int)
    assert isinstance(b.local_id, str)
    assert _schema_accepts_local_id_type(7)
    assert _schema_accepts_local_id_type("7")


@pytest.mark.parametrize(
    "field,value",
    [
        ("issuer", ""),
        ("issuer", "   "),
        ("issuer", "has space"),
        ("tenant_id", ""),
        ("tenant_id", "\t"),
        ("tenant_id", "bad tenant"),
    ],
)
def test_empty_whitespace_invalid_issuer_tenant(field, value):
    payload = {
        "issuer": "m02-test-issuer-a",
        "entity_type": "user_id",
        "local_id": 7,
        "tenant_id": "m02-test-tenant-a",
    }
    payload[field] = value
    with pytest.raises(ValidationError):
        TypedRef.model_validate(payload)


def test_issuer_tenant_max_length_128():
    too_long = "z" * 129
    with pytest.raises(ValidationError):
        TypedRef(
            issuer=too_long,
            entity_type="user_id",
            local_id=1,
            tenant_id="m02-test-tenant-a",
        )
    with pytest.raises(ValidationError):
        TypedRef(
            issuer="m02-test-issuer-a",
            entity_type="user_id",
            local_id=1,
            tenant_id=too_long,
        )


def test_schema_issuer_tenant_patterns_documented():
    data = _load("entity-ids.schema.json")
    for name in ("Issuer", "TenantId"):
        props = data["definitions"][name]
        assert props["maxLength"] == 128
        assert props["minLength"] == 1
        assert "pattern" in props
