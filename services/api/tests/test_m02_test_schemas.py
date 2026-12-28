"""P1-02 M02-TEST: shared Pydantic ↔ JSON Schema parity table."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError
from referencing import Registry, Resource

from app.m02_test.constants import ENTITY_TYPES
from app.m02_test.typed_ref import (
    BareIdError,
    TypedRef,
    is_valid_issuer_or_tenant,
    is_valid_local_id_value,
    parse_typed_ref,
    reject_bare_id,
)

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

# typed-ref.schema.json $id lives under this base; relative $ref filenames resolve here.
_SCHEMA_BASE = "https://mywave.local/schemas/m02-test/"


def _load(name: str) -> dict:
    path = SCHEMA_DIR / name
    assert path.is_file(), f"missing schema: {path}"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _registry() -> Registry:
    """Register every m02-test schema by $id and by relative filename / resolved URI."""
    registry = Registry()
    for name in SCHEMA_FILES:
        data = _load(name)
        resource = Resource.from_contents(data)
        registry = registry.with_resource(data["$id"], resource)
        registry = registry.with_resource(name, resource)
        registry = registry.with_resource(_SCHEMA_BASE + name, resource)
    return registry


def _typed_ref_validator() -> Draft202012Validator:
    return Draft202012Validator(
        _load("typed-ref.schema.json"),
        registry=_registry(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def pydantic_accepts_typed_ref(
    local_id=None,
    issuer="m02-test-issuer-a",
    tenant_id="m02-test-tenant-a",
) -> bool:
    payload = {
        "issuer": issuer,
        "entity_type": "user_id",
        "local_id": "ok" if local_id is None else local_id,
        "tenant_id": tenant_id,
    }
    if local_id is not None:
        payload["local_id"] = local_id
    try:
        TypedRef.model_validate(payload)
        return True
    except ValidationError:
        return False


def json_schema_accepts_typed_ref(
    local_id=None,
    issuer="m02-test-issuer-a",
    tenant_id="m02-test-tenant-a",
) -> bool:
    payload = {
        "issuer": issuer,
        "entity_type": "user_id",
        "local_id": "ok" if local_id is None else local_id,
        "tenant_id": tenant_id,
    }
    if local_id is not None:
        payload["local_id"] = local_id
    try:
        _typed_ref_validator().validate(payload)
        return True
    except JsonSchemaValidationError:
        return False
    except Exception:
        # Unresolvable $ref or similar must not silently pass as accept.
        return False


# Shared positive/negative table — both validators must agree on every row.
PARITY_CASES = [
    # positives
    {"name": "str_7", "local_id": "7", "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": True},
    {"name": "str_ok", "local_id": "u-a-0001", "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": True},
    {"name": "str_128", "local_id": "y" * 128, "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": True},
    # negatives — bool
    {"name": "bool_true", "local_id": True, "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": False},
    {"name": "bool_false", "local_id": False, "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": False},
    # negatives — whitespace-only / empty
    {"name": "ws_only", "local_id": "   ", "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": False},
    {"name": "empty_str", "local_id": "", "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": False},
    # negatives — float / int
    {"name": "float_7_0", "local_id": 7.0, "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": False},
    {"name": "int_7", "local_id": 7, "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": False},
    {"name": "int_129_digits", "local_id": int("9" * 129), "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": False},
    # negatives — length
    {"name": "str_129", "local_id": "x" * 129, "issuer": "m02-test-issuer-a", "tenant_id": "m02-test-tenant-a", "accept": False},
    # negatives — issuer/tenant
    {"name": "empty_issuer", "local_id": "7", "issuer": "", "tenant_id": "m02-test-tenant-a", "accept": False},
    {"name": "ws_issuer", "local_id": "7", "issuer": "   ", "tenant_id": "m02-test-tenant-a", "accept": False},
    {"name": "space_issuer", "local_id": "7", "issuer": "bad issuer", "tenant_id": "m02-test-tenant-a", "accept": False},
    {"name": "empty_tenant", "local_id": "7", "issuer": "m02-test-issuer-a", "tenant_id": "", "accept": False},
    {"name": "ws_tenant", "local_id": "7", "issuer": "m02-test-issuer-a", "tenant_id": "\t", "accept": False},
    {"name": "space_tenant", "local_id": "7", "issuer": "m02-test-issuer-a", "tenant_id": "bad tenant", "accept": False},
]


@pytest.mark.parametrize("case", PARITY_CASES, ids=lambda c: c["name"])
def test_pydantic_jsonschema_parity_table(case):
    expected = case["accept"]
    py = pydantic_accepts_typed_ref(
        local_id=case["local_id"],
        issuer=case["issuer"],
        tenant_id=case["tenant_id"],
    )
    js = json_schema_accepts_typed_ref(
        local_id=case["local_id"],
        issuer=case["issuer"],
        tenant_id=case["tenant_id"],
    )
    assert py is expected, f"pydantic mismatch for {case['name']}"
    assert js is expected, f"json-schema mismatch for {case['name']}"
    assert py == js


def test_helper_rules_match_parity_source():
    assert is_valid_local_id_value("7") is True
    assert is_valid_local_id_value(7) is False
    assert is_valid_local_id_value(7.0) is False
    assert is_valid_local_id_value(True) is False
    assert is_valid_local_id_value("   ") is False
    assert is_valid_local_id_value("9" * 129) is False
    assert is_valid_issuer_or_tenant("m02-test-issuer-a") is True
    assert is_valid_issuer_or_tenant("   ") is False


def test_schema_files_are_valid_json_and_declare_draft():
    for name in SCHEMA_FILES:
        data = _load(name)
        assert "$schema" in data
        assert "json-schema.org" in data["$schema"]


def test_entity_types_cover_required_ids():
    data = _load("entity-ids.schema.json")
    enum = data["definitions"]["EntityType"]["enum"]
    for required in ENTITY_TYPES:
        assert required in enum


def test_typed_ref_schema_requires_four_fields():
    data = _load("typed-ref.schema.json")
    assert set(data["required"]) == {"issuer", "entity_type", "local_id", "tenant_id"}


def test_local_id_schema_is_string_only():
    local = _load("entity-ids.schema.json")["definitions"]["LocalId"]
    assert local["type"] == "string"
    assert local["maxLength"] == 128
    assert "pattern" in local
    assert "oneOf" not in local


def test_organization_collision_uses_string_seven():
    data = _load("organization-tenant.schema.json")
    collision = data["definitions"]["CollisionFixture"]["properties"]
    assert collision["org_a"]["properties"]["local_id"]["const"] == "7"
    assert collision["org_b"]["properties"]["local_id"]["const"] == "7"


def test_typed_ref_accepts_complete_ref():
    ref = parse_typed_ref(
        {
            "issuer": "m02-test-issuer-a",
            "entity_type": "user_id",
            "local_id": "7",
            "tenant_id": "m02-test-tenant-a",
        }
    )
    assert ref.normalized_local_id() == "7"


def test_typed_ref_rejects_unknown_entity_type():
    with pytest.raises(ValidationError):
        TypedRef(
            issuer="m02-test-issuer-a",
            entity_type="unknown_id",
            local_id="1",
            tenant_id="m02-test-tenant-a",
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"user_id": 7},
        {"local_id": "7"},
        {"id": "7"},
        {"entity_type": "user_id", "local_id": "7"},
        {"issuer": "a", "entity_type": "user_id", "local_id": "7"},
        {"tenant_id": "t", "entity_type": "user_id", "local_id": "7"},
    ],
)
def test_bare_ids_rejected(payload):
    with pytest.raises(BareIdError):
        reject_bare_id(payload)


def test_int7_rejected_str7_accepted_canonical():
    """Strict string-only: int 7 rejected; str '7' accepted (one canonical format)."""
    assert pydantic_accepts_typed_ref(local_id=7) is False
    assert json_schema_accepts_typed_ref(local_id=7) is False
    assert pydantic_accepts_typed_ref(local_id="7") is True
    assert json_schema_accepts_typed_ref(local_id="7") is True


def test_draft202012_validator_resolves_typed_ref_relative_refs():
    """Real Draft202012Validator must resolve entity-ids.schema.json $ref targets."""
    validator = _typed_ref_validator()
    validator.validate(
        {
            "issuer": "m02-test-issuer-a",
            "entity_type": "user_id",
            "local_id": "7",
            "tenant_id": "m02-test-tenant-a",
        }
    )
