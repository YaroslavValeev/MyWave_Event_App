"""Load and validate the P1-04 contract passport (JSON Schema + Pydantic)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from app.p1_04_integration_contracts.schemas import ContractPassport

SCHEMA_DIR = (
    Path(__file__).resolve().parents[4]
    / "packages"
    / "shared-schema"
    / "p1-04-integration-contracts"
)

_SCHEMA_BASE = "https://mywave.local/schemas/p1-04-integration-contracts/"

SCHEMA_FILES = (
    "typed-ref.schema.json",
    "ownership-matrix.schema.json",
    "knowledge-template.schema.json",
    "contract-passport.schema.json",
    "envelope.schema.json",
    "calendar-projection.schema.json",
)


def schema_dir() -> Path:
    return SCHEMA_DIR


def load_json(name: str) -> dict[str, Any]:
    path = SCHEMA_DIR / name
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=1)
def _registry() -> Registry:
    """Register schemas by $id, relative filename, and resolved URI."""
    registry: Registry = Registry()
    for name in SCHEMA_FILES:
        data = load_json(name)
        resource = Resource.from_contents(data)
        registry = registry.with_resource(data["$id"], resource)
        registry = registry.with_resource(name, resource)
        registry = registry.with_resource(_SCHEMA_BASE + name, resource)
    return registry


def passport_validator() -> Draft202012Validator:
    schema = load_json("contract-passport.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(
        schema,
        registry=_registry(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def envelope_validator() -> Draft202012Validator:
    schema = load_json("envelope.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(
        schema,
        registry=_registry(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def projection_validator() -> Draft202012Validator:
    schema = load_json("calendar-projection.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(
        schema,
        registry=_registry(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def knowledge_validator() -> Draft202012Validator:
    schema = load_json("knowledge-template.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(
        schema,
        registry=_registry(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def ownership_validator() -> Draft202012Validator:
    schema = load_json("ownership-matrix.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(
        schema,
        registry=_registry(),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def load_passport_fixture() -> dict[str, Any]:
    return load_json("passport.fixture.json")


def validate_passport(data: dict[str, Any]) -> ContractPassport:
    passport_validator().validate(data)
    return ContractPassport.model_validate(data)


def canonical_passport() -> ContractPassport:
    return validate_passport(load_passport_fixture())
