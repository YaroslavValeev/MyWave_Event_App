"""P1-04: JSON Schema Draft202012Validator + Pydantic parity for passport/envelope."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import get_args

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError

from app.p1_04_integration_contracts.constants import (
    ALLOWED_DISCIPLINES,
    ALLOWED_EVENT_LEVELS,
    ALLOWED_EVENT_TYPES,
    ALLOWED_REGIONS,
    CONTRACT_VERSION,
)
from app.p1_04_integration_contracts.errors import EntityTypeDenied
from app.p1_04_integration_contracts.fixtures import make_envelope, make_payload, template_ref
from app.p1_04_integration_contracts.passport import (
    canonical_passport,
    envelope_validator,
    knowledge_validator,
    load_passport_fixture,
    ownership_validator,
    passport_validator,
    schema_dir,
    validate_passport,
)
from app.p1_04_integration_contracts.schemas import (
    AllowedPayload,
    CalendarProjectionView,
    ContractPassport,
    IntegrationEnvelope,
    KnowledgeTemplateRef,
    TypedRef,
)

SCHEMA_DIR = (
    Path(__file__).resolve().parents[3]
    / "packages"
    / "shared-schema"
    / "p1-04-integration-contracts"
)


def test_schema_dir_matches_package():
    assert schema_dir() == SCHEMA_DIR
    assert (SCHEMA_DIR / "passport.fixture.json").is_file()


def test_schema_files_exist_and_are_draft_2020_12():
    for name in (
        "typed-ref.schema.json",
        "ownership-matrix.schema.json",
        "knowledge-template.schema.json",
        "contract-passport.schema.json",
        "envelope.schema.json",
        "calendar-projection.schema.json",
    ):
        path = SCHEMA_DIR / name
        assert path.is_file()
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        Draft202012Validator.check_schema(schema)


def test_canonical_passport_passes_schema_and_pydantic():
    raw = load_passport_fixture()
    passport_validator().validate(raw)
    model = ContractPassport.model_validate(raw)
    assert model.synthetic_event_id == "m02-test-evt-0001"
    assert model.unknown_never_promoted_to_verified is True
    assert model.ownership.calendar.role == "read_only_projection"
    assert model.ownership.calendar.may_mutate_event_app is False
    assert canonical_passport().contract_id == model.contract_id


def test_passport_rejects_extra_and_forbidden_top_level():
    raw = load_passport_fixture()
    bad = {**raw, "roster": ["athlete-1"]}
    with pytest.raises(JsonSchemaValidationError):
        passport_validator().validate(bad)
    with pytest.raises(ValidationError):
        ContractPassport.model_validate(bad)

    missing_forbidden = copy.deepcopy(raw)
    missing_forbidden["forbidden_fields"] = ["roster"]
    with pytest.raises((JsonSchemaValidationError, ValidationError)):
        validate_passport(missing_forbidden)


def test_valid_envelope_passes_schema_and_pydantic():
    env = make_envelope()
    payload = env.model_dump(mode="json")
    envelope_validator().validate(payload)
    IntegrationEnvelope.model_validate(payload)


def test_envelope_rejects_additional_properties():
    env = make_envelope().model_dump(mode="json")
    env["email"] = "leak@example.com"
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(env)
    with pytest.raises(ValidationError):
        IntegrationEnvelope.model_validate(env)


def test_envelope_payload_rejects_forbidden_via_schema():
    env = make_envelope().model_dump(mode="json")
    env["payload"]["phone"] = "+70000000000"
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(env)


def test_typed_ref_and_knowledge_schema_parity():
    ref = {
        "issuer": "m02-test-issuer-a",
        "entity_type": "event_id",
        "local_id": "m02-test-evt-0001",
        "tenant_id": "m02-test-tenant-a",
    }
    TypedRef.model_validate(ref)

    tpl = template_ref().model_dump(mode="json")
    knowledge_validator().validate(tpl)
    KnowledgeTemplateRef.model_validate(tpl)


def test_ownership_matrix_schema():
    raw = load_passport_fixture()["ownership"]
    ownership_validator().validate(raw)


def test_passport_rejects_unknown_promotion_flag_false():
    raw = load_passport_fixture()
    raw = {**raw, "unknown_never_promoted_to_verified": False}
    with pytest.raises(JsonSchemaValidationError):
        passport_validator().validate(raw)


def test_make_payload_without_knowledge():
    payload = make_payload(with_knowledge=False)
    assert payload.knowledge_template_ref is None


CODE_ALLOWLISTS = {
    "event_level": ALLOWED_EVENT_LEVELS,
    "discipline": ALLOWED_DISCIPLINES,
    "region": ALLOWED_REGIONS,
    "event_type": ALLOWED_EVENT_TYPES,
}


@pytest.mark.parametrize("field", sorted(CODE_ALLOWLISTS))
def test_code_allowlists_match_in_constants_pydantic_and_json_schemas(field):
    expected = CODE_ALLOWLISTS[field]
    envelope = json.loads((SCHEMA_DIR / "envelope.schema.json").read_text(encoding="utf-8"))
    projection = json.loads(
        (SCHEMA_DIR / "calendar-projection.schema.json").read_text(encoding="utf-8")
    )
    assert set(envelope["$defs"]["AllowedPayload"]["properties"][field]["enum"]) == expected
    assert set(projection["properties"][field]["enum"]) == expected
    assert set(get_args(AllowedPayload.model_fields[field].annotation)) == expected
    assert set(get_args(CalendarProjectionView.model_fields[field].annotation)) == expected


@pytest.mark.parametrize("field", sorted(CODE_ALLOWLISTS))
@pytest.mark.parametrize("value", ["not-in-allowlist", "Ivan-Ivanov", "", "MOSCOW", 7, None])
def test_code_outside_allowlist_rejected_by_both_layers(field, value):
    env = make_envelope().model_dump(mode="json")
    env["payload"][field] = value
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(env)
    with pytest.raises(ValidationError):
        IntegrationEnvelope.model_validate(env)


@pytest.mark.parametrize("field", ["producer", "consumer", "deadline", "contract_version"])
def test_lifecycle_metadata_is_required_by_both_layers(field):
    env = make_envelope().model_dump(mode="json")
    del env[field]
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(env)
    with pytest.raises(ValidationError):
        IntegrationEnvelope.model_validate(env)


@pytest.mark.parametrize("slot", ["event_ref", "organization_ref", "template_ref"])
def test_wrong_entity_type_in_slot_rejected_by_both_layers(slot):
    env = make_envelope().model_dump(mode="json")
    holder = env["payload"]["knowledge_template_ref"] if slot == "template_ref" else env
    holder[slot]["entity_type"] = "document_id"
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(env)
    with pytest.raises(EntityTypeDenied):
        IntegrationEnvelope.model_validate(env)


def test_passport_fixture_declares_the_active_contract_version():
    assert load_passport_fixture()["version"] == CONTRACT_VERSION
