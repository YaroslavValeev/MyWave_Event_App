"""P1-03: JSON Schema files + real jsonschema ↔ Pydantic parity table."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError
from referencing import Registry, Resource

from app.p1_03_legal_profile.constants import (
    INDEPENDENT_STATUSES,
    PROCESSING_BASES,
    REAL_PII_MARKERS,
)
from app.p1_03_legal_profile.fixtures import make_profile
from app.p1_03_legal_profile.schemas import LegalProfile, is_valid_strict_id

SCHEMA_DIR = (
    Path(__file__).resolve().parents[3]
    / "packages"
    / "shared-schema"
    / "p1-03-legal-profile"
)

SCHEMA_FILES = [
    "identity-ids.schema.json",
    "statuses.schema.json",
    "signer-authority.schema.json",
    "consent.schema.json",
    "evidence.schema.json",
    "legal-profile.schema.json",
]


def _load(name: str) -> dict:
    path = SCHEMA_DIR / name
    assert path.is_file(), f"missing schema: {path}"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _registry() -> Registry:
    registry = Registry()
    for name in SCHEMA_FILES:
        data = _load(name)
        registry = registry.with_resource(data["$id"], Resource.from_contents(data))
    return registry


def json_schema_accepts_profile(payload: dict) -> bool:
    schema = _load("legal-profile.schema.json")
    validator = Draft202012Validator(
        schema,
        registry=_registry(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    try:
        validator.validate(payload)
        return True
    except JsonSchemaValidationError:
        return False


def pydantic_accepts_profile(payload: dict) -> bool:
    try:
        LegalProfile.model_validate(payload)
        return True
    except ValidationError:
        return False


def _base_payload(**overrides) -> dict:
    profile = make_profile()
    data = json.loads(profile.model_dump_json())
    data.update(overrides)
    return data


def test_schema_files_are_valid_json_and_declare_draft():
    for name in SCHEMA_FILES:
        data = _load(name)
        assert "$schema" in data
        assert "json-schema.org" in data["$schema"]
        assert data.get("$id") or data.get("title")


def test_identity_fields_are_separate_string_only():
    data = _load("identity-ids.schema.json")
    required = set(data["required"])
    assert required == {
        "legal_entity_id",
        "organization_id",
        "tenant_id",
        "pd_operator_id",
    }
    strict = data["definitions"]["StrictId"]
    assert strict["type"] == "string"
    assert strict["maxLength"] == 128
    assert "pattern" in strict


def test_five_independent_statuses_in_schema():
    data = _load("statuses.schema.json")
    assert set(data["required"]) == set(INDEPENDENT_STATUSES)
    enum = set(data["definitions"]["IndependentStatus"]["enum"])
    assert "UNKNOWN" in enum and "DRAFT" in enum and "SYNTHETIC_ACTIVE" in enum


def test_processing_bases_and_real_pii_forbidden_listed():
    data = _load("legal-profile.schema.json")
    assert set(data["definitions"]["ProcessingBasis"]["enum"]) == set(PROCESSING_BASES)
    forbidden = set(data["definitions"]["RealPiiForbidden"]["enum"])
    assert forbidden == set(REAL_PII_MARKERS)


def test_official_release_forbidden_const_true():
    props = _load("legal-profile.schema.json")["properties"]
    assert props["official_release_forbidden"]["const"] is True
    assert props["synthetic_marker"]["const"] == "SYNTHETIC"
    assert props["is_synthetic"]["const"] is True


def test_valid_profile_accepted_by_both():
    payload = _base_payload()
    assert pydantic_accepts_profile(payload) is True
    assert json_schema_accepts_profile(payload) is True


# Shared positive/negative table — both validators must agree on every row.
PARITY_CASES = [
    # positives — identity strings
    {
        "name": "id_ok",
        "patch": {"tenant_id": "p1-03-tenant-a"},
        "accept": True,
    },
    {
        "name": "id_128",
        "patch": {"tenant_id": "t" * 128},
        "accept": True,
    },
    # negatives — bool
    {"name": "bool_true_tenant", "patch": {"tenant_id": True}, "accept": False},
    {"name": "bool_false_org", "patch": {"organization_id": False}, "accept": False},
    # negatives — whitespace-only
    {"name": "ws_only_tenant", "patch": {"tenant_id": "   "}, "accept": False},
    {"name": "empty_legal", "patch": {"legal_entity_id": ""}, "accept": False},
    {"name": "tab_pd", "patch": {"pd_operator_id": "\t"}, "accept": False},
    # negatives — float / int IDs
    {"name": "float_tenant", "patch": {"tenant_id": 7.0}, "accept": False},
    {"name": "int_org", "patch": {"organization_id": 7}, "accept": False},
    # negatives — length
    {"name": "id_129", "patch": {"tenant_id": "x" * 129}, "accept": False},
    # negatives — synthetic marker / flags
    {"name": "bad_marker", "patch": {"synthetic_marker": "REAL"}, "accept": False},
    {"name": "is_synthetic_false", "patch": {"is_synthetic": False}, "accept": False},
    {
        "name": "official_release_false",
        "patch": {"official_release_forbidden": False},
        "accept": False,
    },
    # negatives — real PII category
    {
        "name": "real_pii_category",
        "patch": {"data_category": "REAL_EMAIL"},
        "accept": False,
    },
    # negatives — missing consent when required
    {
        "name": "consent_required_missing",
        "patch": {
            "processing_basis": "SYNTHETIC_CONSENT",
            "consent_version": None,
        },
        "accept": False,
    },
    # positive — consent present
    {
        "name": "consent_required_ok",
        "patch": {
            "processing_basis": "SYNTHETIC_CONSENT",
            "consent_version": "SYNTHETIC-consent-v1-a",
        },
        "accept": True,
    },
]


@pytest.mark.parametrize("case", PARITY_CASES, ids=lambda c: c["name"])
def test_pydantic_jsonschema_parity_table(case):
    payload = _base_payload(**case["patch"])
    expected = case["accept"]
    py = pydantic_accepts_profile(payload)
    js = json_schema_accepts_profile(payload)
    assert py is expected, f"pydantic mismatch for {case['name']}: {py}"
    assert js is expected, f"json-schema mismatch for {case['name']}: {js}"
    assert py == js


def test_strict_id_helper_matches_parity_source():
    assert is_valid_strict_id("7") is True
    assert is_valid_strict_id(7) is False
    assert is_valid_strict_id(7.0) is False
    assert is_valid_strict_id(True) is False
    assert is_valid_strict_id("   ") is False
    assert is_valid_strict_id("x" * 129) is False
    assert is_valid_strict_id("x" * 128) is True


def test_valid_to_must_exceed_valid_from():
    profile = make_profile()
    payload = json.loads(profile.model_dump_json())
    payload["valid_to"] = payload["valid_from"]
    assert pydantic_accepts_profile(payload) is False
