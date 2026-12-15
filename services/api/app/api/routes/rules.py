"""Rules catalog API (+ venues / legal_basis catalogs for phase A)."""

from __future__ import annotations

from fastapi import APIRouter

from app.domain.legal_basis import legal_basis_payload
from app.domain.rules_catalog import catalog_payload
from app.domain.venues_catalog import venue_payload
from app.schemas.external_ref import LegalBasisCatalogOut, VenuesCatalogOut
from app.schemas.rules import RulesCatalogOut

router = APIRouter(prefix="/rules", tags=["rules"])


@router.get("/catalog", response_model=RulesCatalogOut)
def rules_catalog() -> RulesCatalogOut:
    return RulesCatalogOut.model_validate(catalog_payload())


@router.get("/venues", response_model=VenuesCatalogOut)
def venues_catalog() -> VenuesCatalogOut:
    return VenuesCatalogOut.model_validate(venue_payload())


@router.get("/legal-basis-codes", response_model=LegalBasisCatalogOut)
def legal_basis_catalog() -> LegalBasisCatalogOut:
    return LegalBasisCatalogOut.model_validate(legal_basis_payload())
