"""P1-03: five independent statuses never collapse."""

from __future__ import annotations

import pytest

from app.p1_03_legal_profile.constants import ACTIVE_STATUS, INDEPENDENT_STATUSES
from app.p1_03_legal_profile.errors import OfficialReleaseForbidden
from app.p1_03_legal_profile.fixtures import make_fully_active_synthetic_profile, make_profile
from app.p1_03_legal_profile.policy import try_official_release


def test_defaults_are_unknown_not_active():
    profile = make_profile()
    for name in INDEPENDENT_STATUSES:
        assert getattr(profile, name) == "UNKNOWN"


def test_technical_activation_does_not_imply_others():
    profile = make_profile(
        technical_activation_status=ACTIVE_STATUS,
        pd_operator_status="UNKNOWN",
        accreditation_status="DRAFT",
        registration_status="DRAFT",
        authority_status="UNKNOWN",
    )
    assert profile.technical_activation_status == ACTIVE_STATUS
    assert profile.pd_operator_status != ACTIVE_STATUS
    assert profile.accreditation_status != ACTIVE_STATUS
    assert profile.registration_status != ACTIVE_STATUS
    assert profile.authority_status != ACTIVE_STATUS


def test_each_status_can_differ_independently():
    profile = make_profile(
        registration_status=ACTIVE_STATUS,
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
        assert getattr(profile, name) == ACTIVE_STATUS
    with pytest.raises(OfficialReleaseForbidden):
        try_official_release(profile)
