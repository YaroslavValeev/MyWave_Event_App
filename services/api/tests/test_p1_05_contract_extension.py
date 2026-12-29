"""Черновик расширения контракта v3 и отказ P1-04 v2."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from app.p1_04_integration_contracts.schemas import IntegrationEnvelope
from app.p1_05_organizer_brief.constants import MULTI_DISCIPLINE_EXCHANGE_READINESS

_SCHEMA_DIR = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "packages"
    / "shared-schema"
    / "p1-05-organizer-brief"
    / "contract-extension-draft"
)
DRAFT = _SCHEMA_DIR / "envelope-v3-sport-program.schema.json"


def test_multi_discipline_readiness_unknown():
    assert MULTI_DISCIPLINE_EXCHANGE_READINESS == "UNKNOWN"


def test_draft_v3_schema_accepts_sport_program_list():
    schema = json.loads(DRAFT.read_text(encoding="utf-8"))
    instance = {
        "contract_id": "p1-04-event-app-calendar-knowledge",
        "contract_version": "3.0.0-draft",
        "multi_discipline_exchange_readiness": "UNKNOWN",
        "sport_program": [
            {
                "program_item_id": "m02-test-prog-0001",
                "discipline": "wakeboard_boat",
                "categories": ["Открытая группа"],
                "rules_version": "v1",
                "knowledge_template_ref": {"template_id": "x"},
            },
            {
                "program_item_id": "m02-test-prog-0002",
                "discipline": "wakesurf_boat",
                "categories": ["Открытая группа"],
                "rules_version": "v1",
                "knowledge_template_ref": {"template_id": "x"},
            },
        ],
    }
    Draft202012Validator(schema).validate(instance)


def test_p1_04_v2_envelope_rejects_sport_program_field():
    from app.p1_04_integration_contracts.fixtures import make_envelope

    env = make_envelope()
    raw = env.model_dump(mode="json")
    raw["sport_program"] = [{"program_item_id": "x", "discipline": "wakeboard_boat"}]
    with pytest.raises(Exception):
        IntegrationEnvelope.model_validate(raw)
