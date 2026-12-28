"""P1-04: forbidden-field guardrails (Pydantic + JSON Schema + recursive scan)."""

from __future__ import annotations

import copy

import pytest
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError

from app.p1_04_integration_contracts.constants import FORBIDDEN_FIELD_KEYS
from app.p1_04_integration_contracts.errors import ForbiddenFieldError
from app.p1_04_integration_contracts.fixtures import make_envelope
from app.p1_04_integration_contracts.forbidden import (
    assert_no_forbidden_fields,
    json_schema_forbidden_key_present,
)
from app.p1_04_integration_contracts.passport import envelope_validator
from app.p1_04_integration_contracts.schemas import IntegrationEnvelope


FORBIDDEN_SAMPLES = sorted(FORBIDDEN_FIELD_KEYS)


@pytest.mark.parametrize("key", FORBIDDEN_SAMPLES)
def test_top_level_forbidden_rejected_by_pydantic_and_schema(key):
    env = make_envelope().model_dump(mode="json")
    env[key] = "LEAK"
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(env)
    with pytest.raises((ValidationError, ForbiddenFieldError)):
        IntegrationEnvelope.model_validate(env)


@pytest.mark.parametrize(
    "key",
    [
        "roster",
        "email",
        "phone",
        "telegram",
        "contact",
        "medical",
        "passport",
        "snils",
        "id_document",
        "birth_cert",
        "athlete_list",
        "participant_list",
        "health",
        "clearance_doc",
        "diagnosis",
        "inn_personal",
        "address",
    ],
)
def test_nested_forbidden_in_payload_rejected(key):
    env = make_envelope().model_dump(mode="json")
    env["payload"][key] = {"nested": True}
    # JSON Schema additionalProperties:false + not/required
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(env)
    with pytest.raises((ValidationError, ForbiddenFieldError)):
        IntegrationEnvelope.model_validate(env)


def test_deeply_nested_forbidden_caught_by_recursive_guard():
    blob = {
        "ok": True,
        "wrapper": {
            "inner": {
                "medical": {"diagnosis": "x"},
            }
        },
    }
    with pytest.raises(ForbiddenFieldError):
        assert_no_forbidden_fields(blob)
    assert json_schema_forbidden_key_present(blob) == "medical"


def test_roster_list_leak_rejected():
    env = make_envelope().model_dump(mode="json")
    env["payload"]["roster"] = [{"name": "Athlete"}]
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(env)
    assert json_schema_forbidden_key_present(env["payload"]) == "roster"


def test_clean_envelope_has_no_forbidden_keys():
    env = make_envelope().model_dump(mode="json")
    assert json_schema_forbidden_key_present(env) is None
    assert_no_forbidden_fields(env)


def test_copy_with_contact_block_rejected():
    env = make_envelope().model_dump(mode="json")
    bad = copy.deepcopy(env)
    bad["payload"]["contact"] = {"email": "a@b.c", "phone": "1"}
    with pytest.raises(JsonSchemaValidationError):
        envelope_validator().validate(bad)
