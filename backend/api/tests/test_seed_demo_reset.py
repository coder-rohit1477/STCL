"""`seed_demo --reset` must always rebuild the same clean demonstration state.

The bug this file guards: approving the pending driver is a **one-way** move,
because VERIFIED is terminal in the shared contract. `--reset` wiped the
activity rows but left that approval standing, so once the Admin -> Driver
Verification walkthrough had been rehearsed the dataset held no driver awaiting
review — the demo step could not be repeated, and `verify_phase6` failed on
"a driver awaits verification".

The distinction these tests pin down:

* an **ordinary** `seed_demo` run still never undoes a real approval
* an explicit **`--reset`** always restores the documented clean state

The verification rules themselves are unchanged, and the last test in this file
asserts that: PENDING -> VERIFIED through the admin, VERIFIED terminal, approval
does not put a driver online, REJECTED -> resubmit -> PENDING, and no
self-verification.
"""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command

from accounts import verification
from accounts.models import DriverProfile
from core import domain

PENDING_DRIVER_PHONE = "+919000000606"
REJECTED_DRIVER_PHONE = "+919000000707"
VERIFIED_DRIVER_PHONE = "+919000000202"
ADMIN_PHONE = "+919000000303"


def _profile(phone: str = PENDING_DRIVER_PHONE) -> DriverProfile:
    return DriverProfile.objects.get(user__phone=phone)


def _seed(*args) -> str:
    """Run seed_demo with `args`, returning what it printed."""
    out = StringIO()
    call_command("seed_demo", *args, stdout=out)
    return out.getvalue()


@pytest.fixture
def seeded(db, settings):
    """A freshly reset demo dataset, the state `make demo-reset` produces."""
    settings.STCL_DEMO_MODE = True
    return _seed("--reset")


# ------------------------------------------------------------------ the bug


def test_1_fresh_reset_creates_the_pending_driver(seeded):
    """A clean demo state always contains a driver awaiting verification."""
    profile = _profile()
    assert profile.verification_state == domain.VERIFICATION_PENDING
    assert profile.is_online is False
    # The admin has something to review, not an empty document set.
    assert profile.has_submitted_documents
    assert profile.licence_number
    assert profile.identity_number


def test_2_approval_through_the_service_verifies_the_driver(seeded, django_user_model):
    """The demo step itself: an admin approves, and the driver becomes VERIFIED."""
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)

    verification.approve(public_id=_profile().public_id, actor=admin)

    profile = _profile()
    assert profile.verification_state == domain.VERIFICATION_VERIFIED
    # Approval grants eligibility, never availability.
    assert profile.is_online is False


def test_3_reset_restores_the_driver_after_an_approval(seeded, django_user_model):
    """The regression: --reset must undo a rehearsed approval."""
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)
    verification.approve(public_id=_profile().public_id, actor=admin)
    assert _profile().verification_state == domain.VERIFICATION_VERIFIED

    _seed("--reset")

    profile = _profile()
    assert profile.verification_state == domain.VERIFICATION_PENDING
    assert profile.is_online is False
    assert profile.has_submitted_documents
    # The approval's audit trail is cleared too, not just the state.
    assert profile.verified_at is None
    assert profile.verified_by is None


def test_4_reset_is_idempotent(seeded, django_user_model):
    """Running --reset repeatedly keeps producing the same clean state."""
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)
    verification.approve(public_id=_profile().public_id, actor=admin)

    for _ in range(3):
        _seed("--reset")
        profile = _profile()
        assert profile.verification_state == domain.VERIFICATION_PENDING
        assert profile.is_online is False


def test_5_printed_status_matches_the_database(seeded, django_user_model):
    """The seeder must never caption a driver's state inaccurately.

    It once printed "VERIFIED, awaiting admin review" — a line that contradicts
    itself and would mislead anyone reading the demo output.
    """
    assert "Rahul Verma — PENDING, awaiting admin review" in seeded
    assert _profile().verification_state == domain.VERIFICATION_PENDING

    admin = django_user_model.objects.get(phone=ADMIN_PHONE)
    verification.approve(public_id=_profile().public_id, actor=admin)
    printed = _seed()

    assert _profile().verification_state == domain.VERIFICATION_VERIFIED
    assert "Rahul Verma — VERIFIED" in printed
    assert "VERIFIED, awaiting admin review" not in printed
    assert "awaiting admin review" not in printed


# --------------------------------------------- the distinction being preserved


def test_an_ordinary_seed_run_never_undoes_an_approval(seeded, django_user_model):
    """Only the explicit --reset path restores the fixture.

    A plain re-run is a top-up, not a rebuild: it must leave a real approval
    alone, which is the behaviour `_pending_driver` was written to protect.
    """
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)
    verification.approve(public_id=_profile().public_id, actor=admin)

    _seed()
    assert _profile().verification_state == domain.VERIFICATION_VERIFIED

    _seed("--accounts-only")
    assert _profile().verification_state == domain.VERIFICATION_VERIFIED

    _seed("--reset")
    assert _profile().verification_state == domain.VERIFICATION_PENDING


def test_reset_leaves_the_other_demo_drivers_at_their_documented_states(seeded):
    """The clean state has one driver of each kind, however often it is rebuilt."""
    _seed("--reset")

    assert _profile(VERIFIED_DRIVER_PHONE).verification_state == domain.VERIFICATION_VERIFIED
    assert _profile(VERIFIED_DRIVER_PHONE).is_online is True
    assert _profile(REJECTED_DRIVER_PHONE).verification_state == domain.VERIFICATION_REJECTED
    assert _profile().verification_state == domain.VERIFICATION_PENDING


# ------------------------------------- the verification rules are NOT relaxed


def test_reset_does_not_weaken_any_verification_rule(seeded, django_user_model):
    """The fix is fixture teardown only — the business rules still hold."""
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)

    # PENDING -> VERIFIED works through the admin.
    verification.approve(public_id=_profile().public_id, actor=admin)
    assert _profile().verification_state == domain.VERIFICATION_VERIFIED

    # VERIFIED is still terminal: a driver cannot swap approved documents...
    with pytest.raises(verification.VerificationUnavailable):
        verification.submit_documents(driver=_profile(), licence_number="RJ14-2026-9999")

    # ...and cannot be rejected out of it either.
    with pytest.raises(verification.VerificationUnavailable):
        verification.reject(
            public_id=_profile().public_id, actor=admin, reason="should not be possible"
        )

    # REJECTED -> resubmit -> PENDING still works, and stays offline.
    rejected = _profile(REJECTED_DRIVER_PHONE)
    assert rejected.verification_state == domain.VERIFICATION_REJECTED
    verification.submit_documents(
        driver=rejected,
        licence_number="RJ14-2026-0707C",
        identity_number="AADHAAR-XXXX-0707C",
    )
    resubmitted = _profile(REJECTED_DRIVER_PHONE)
    assert resubmitted.verification_state == domain.VERIFICATION_PENDING
    assert resubmitted.is_online is False


def test_a_driver_cannot_self_verify_through_the_api(seeded, api, django_user_model):
    """The submission serializer has no field that could set a state."""
    driver_user = django_user_model.objects.get(phone=PENDING_DRIVER_PHONE)

    response = api.login_as(driver_user).post(
        "/api/v1/driver/documents/",
        {
            "licence_number": "RJ14-2026-0606",
            "verification_state": domain.VERIFICATION_VERIFIED,
            "is_verified": True,
        },
    )

    assert response.status_code == 200, response.content
    assert _profile().verification_state == domain.VERIFICATION_PENDING
