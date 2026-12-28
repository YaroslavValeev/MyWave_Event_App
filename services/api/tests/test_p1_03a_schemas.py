"""P1-03a: JSON Schema Draft202012Validator + Pydantic parity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError

from app.p1_03a_approval_gate.fingerprint import compute_decision_fingerprint
from app.p1_03a_approval_gate.fixtures import make_approval_request
from app.p1_03a_approval_gate.schemas import ApprovalRequest, Decision, DecisionCommand

SCHEMA_DIR = (
    Path(__file__).resolve().parents[3]
    / "packages"
    / "shared-schema"
    / "p1-03a-approval-gate"
)


def _load(name: str) -> dict:
    path = SCHEMA_DIR / name
    assert path.is_file(), f"missing schema: {path}"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _validator(name: str) -> Draft202012Validator:
    schema = _load(name)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(
        schema,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def test_schema_files_exist_and_are_draft_2020_12():
    for name in (
        "approval-request.schema.json",
        "decision.schema.json",
        "decision-command.schema.json",
        "execution-result.schema.json",
    ):
        schema = _load(name)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        Draft202012Validator.check_schema(schema)


def test_valid_approval_request_passes_schema_and_pydantic():
    req = make_approval_request()
    payload = req.model_dump(mode="json")
    _validator("approval-request.schema.json").validate(payload)
    ApprovalRequest.model_validate(payload)


def test_schema_rejects_unknown_action_and_bool_id():
    req = make_approval_request().model_dump(mode="json")
    bad_action = {**req, "action_type": "REAL_WIRE_TRANSFER"}
    with pytest.raises(JsonSchemaValidationError):
        _validator("approval-request.schema.json").validate(bad_action)
    with pytest.raises(ValidationError):
        ApprovalRequest.model_validate(bad_action)

    bad_id = {**req, "approval_id": True}
    with pytest.raises(ValidationError):
        ApprovalRequest.model_validate(bad_id)


def test_valid_decision_requires_simulated_mode():
    req = make_approval_request()
    fp = compute_decision_fingerprint(req.model_dump(mode="python"))
    decision = {
        "approval_id": req.approval_id,
        "decision": "APPROVED",
        "decision_actor_id": "p1-03a-owner-a",
        "decided_at": "2026-12-28T12:00:00Z",
        "expires_at": req.model_dump(mode="json")["expires_at"],
        "decision_fingerprint": fp,
        "decision_mode": "SIMULATED",
        "reason_code": "SYNTHETIC_OWNER_APPROVE",
        "synthetic_marker": "SYNTHETIC",
        "is_synthetic": True,
    }
    _validator("decision.schema.json").validate(decision)
    Decision.model_validate(decision)

    live = {**decision, "decision_mode": "HUMAN"}
    with pytest.raises(JsonSchemaValidationError):
        _validator("decision.schema.json").validate(live)
    with pytest.raises(ValidationError):
        Decision.model_validate(live)


def test_decision_command_rejects_client_actor_and_nonsimulated_mode():
    with pytest.raises(ValidationError):
        DecisionCommand.model_validate(
            {
                "approval_id": "p1-03a-approval-a-001",
                "decision": "APPROVED",
                "decision_mode": "SIMULATED",
                "reason_code": "SYNTHETIC_OWNER_APPROVE",
                "expected_fingerprint": "a" * 64,
                "decision_actor_id": "p1-03a-owner-a",
            }
        )
    with pytest.raises(ValidationError):
        DecisionCommand.model_validate(
            {
                "approval_id": "p1-03a-approval-a-001",
                "decision": "APPROVED",
                "decision_mode": "HUMAN",
                "reason_code": "SYNTHETIC_OWNER_APPROVE",
                "expected_fingerprint": "a" * 64,
            }
        )
    with pytest.raises(ValidationError):
        DecisionCommand.model_validate(
            {
                "approval_id": "p1-03a-approval-a-001",
                "decision": "APPROVED",
                "decision_mode": "SIMULATED",
                "reason_code": "SYNTHETIC_OWNER_APPROVE",
            }
        )


def test_retention_zero_iso_not_applicable_to_approval_request():
    """P1-03 owns retention; ApprovalRequest has expires_at, not retention_period."""
    fields = set(ApprovalRequest.model_fields)
    assert "retention_period" not in fields
