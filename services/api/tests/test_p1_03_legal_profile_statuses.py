"""P1-03: five independent statuses never collapse."""

from __future__ import annotations

from app.p1_03_legal_profile.constants import INDEPENDENT_STATUSES
from app.p1_03_legal_profile.fixtures import make_fully_active_synthetic_profile, make_profile
from app.p1_03_legal_profile.policy import try_official_release
from app.p1_03_legal_profile.errors import OfficialReleaseForbidden
import pytest


def test_defaults_are_unknown_not_active():
    profile = make_profile()
    for name in INDEPENDENT_STATUSES:
        assert getattr(profile, name) == "UNKNOWN"


def test_technical_activation_does_not_imply_others():
    profile = make_profile(
        technical_activation_status="SYNTHETIC_ACTIVE",
        pd_operator_status="UNKNOWN",
        accreditation_status="DRAFT",
        registration_status="DRAFT",
        authority_status="UNKNOWN",
    )
    assert profile.technical_activation_status == "SYNTHETIC_ACTIVE"
    assert profile.pd_operator_status != "SYNTHETIC_ACTIVE"
    assert profile.accreditation_status != "SYNTHETIC_ACTIVE"
    assert profile.registration_status != "SYNTHETIC_ACTIVE"
    assert profile.authority_status != "SYNTHETIC_ACTIVE"


def test_each_status_can_differ_independently():
    profile = make_profile(
        registration_status="SYNTHETIC_ACTIVE",
        accreditation_status="DRAFT",
        authority_status="SUSPENDED",
        pd_operator_status="EXPIRED",
        technical_activation_status="REVOKED",
    )
    values = {getattr(profile, name) for name in INDEPENDENT_STATUSES}
    assert len(values) == 5


def test_all_five_active_still_not_official():
    profile = make_fully_active_synthetic_profile()
    for name in INDEPENDENT_STATUSES:
        assert getattr(profile, name) == "SYNTHETIC_ACTIVE"
    with pytest.raises(OfficialReleaseForbidden):
        try_official_release(profile)
