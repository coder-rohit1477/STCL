"""Refresh tokens: used once, revocable, and a stolen one is noticed.

simplejwt alone issues a refresh token that works for a day, as often as
anyone likes, and that nothing can withdraw: "signing out" only forgets it
on the device. This module adds three things on top of simplejwt's
blacklist app (which records every issued refresh token as an
`OutstandingToken`):

- **Rotation.** A refresh returns a new pair and blacklists the token it
  was given, inside a row lock, so two simultaneous refreshes of one token
  are decided one after the other, never both on stale state.
- **Reuse detection.** A blacklisted token coming back means two parties
  hold it: the user and someone who copied it. We cannot tell which is
  which, so every refresh token the user holds is revoked and both must
  sign in again. The event is logged on `stcl.security`.
- **A grace window.** Within `STCL_JWT_REUSE_GRACE_SECONDS` of a rotation,
  the same token is answered with a fresh pair instead. That is the benign
  case: two browser tabs refreshing together, or a phone whose network
  dropped the first response. An attacker replaying inside that window
  gains a session the user's next stale reuse would revoke anyway. Only a
  *rotation* opens the window: a token revoked by signing out never gets
  one. Rotations are remembered in the shared cache for exactly the window;
  if the cache is lost, reuse is judged strictly, the safe direction.

Access tokens are not tracked: they live five minutes and are checked
against `is_active` on every request, so revocation reaches them within
one lifetime.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.exceptions import (
    AuthenticationFailed,
    InvalidToken,
    TokenBackendError,
    TokenBackendExpiredToken,
)
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.state import token_backend
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

logger = logging.getLogger("stcl.security")

REUSED = "token_reused"


class TokenReused(AuthenticationFailed):
    default_detail = "This sign-in was used elsewhere, so every session was signed out."
    default_code = REUSED


def rotate(raw: str) -> dict[str, str]:
    """Exchange a refresh token for a new pair, retiring the old token."""
    try:
        payload = _verified_payload(raw)
    except _Expired as error:
        raise InvalidToken("Token is expired") from error
    outstanding = _outstanding(raw, payload)
    user_id = payload[api_settings.USER_ID_CLAIM]

    reused = False
    with transaction.atomic():
        # One rotation per token at a time: a concurrent refresh of the same
        # token waits here and then sees this one's blacklist row.
        locked = OutstandingToken.objects.select_for_update().get(pk=outstanding.pk)
        retired = BlacklistedToken.objects.filter(token=locked).exists()
        if retired and not cache.get(_rotated_key(locked.jti)):
            revoked = revoke_all_for(user_id)
            reused = True
        else:
            user = _active_user(user_id)
            if not retired:
                BlacklistedToken.objects.create(token=locked)
                cache.set(_rotated_key(locked.jti), True, _grace_seconds())
            fresh = RefreshToken.for_user(user)

    if reused:
        # Logged and raised outside the transaction, so the revocation stands.
        logger.warning("refresh token reused: revoked %s session(s) for user %s", revoked, user_id)
        raise TokenReused()
    return {"access": str(fresh.access_token), "refresh": str(fresh)}


def revoke(raw: str) -> bool:
    """Sign one session out. False if the token had already expired."""
    try:
        payload = _verified_payload(raw)
    except _Expired:
        return False  # nothing left to revoke
    BlacklistedToken.objects.get_or_create(token=_outstanding(raw, payload))
    return True


def revoke_all_for(user_id: Any) -> int:
    """Revoke every unexpired refresh token a user holds. Returns how many."""
    live = OutstandingToken.objects.filter(
        user_id=user_id, expires_at__gt=timezone.now(), blacklistedtoken__isnull=True
    )
    rows = [BlacklistedToken(token=token) for token in live]
    BlacklistedToken.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


# ---------------------------------------------------------------- internals


def _grace_seconds() -> int:
    return settings.STCL_JWT_REUSE_GRACE_SECONDS


def _rotated_key(jti: str) -> str:
    return f"stcl:jwt:rotated:{jti}"


class _Expired(Exception):
    """A token we signed whose only fault is having expired."""


def _verified_payload(raw: str) -> dict[str, Any]:
    """Signature, expiry and type checked; the blacklist deliberately not,
    because a blacklisted token is exactly what reuse detection must see."""
    try:
        payload = token_backend.decode(raw, verify=True)
    except TokenBackendExpiredToken as error:
        raise _Expired() from error
    except TokenBackendError as error:
        raise InvalidToken(str(error)) from error
    if payload.get(api_settings.TOKEN_TYPE_CLAIM) != RefreshToken.token_type:
        raise InvalidToken("Token has wrong type")
    if api_settings.JTI_CLAIM not in payload:
        raise InvalidToken("Token has no id")
    return payload


def _outstanding(raw: str, payload: dict[str, Any]) -> OutstandingToken:
    """The token's record. Tokens issued before the blacklist app have none."""
    outstanding, _ = OutstandingToken.objects.get_or_create(
        jti=payload[api_settings.JTI_CLAIM],
        defaults={
            "user_id": payload.get(api_settings.USER_ID_CLAIM),
            "token": raw,
            "created_at": _instant(payload.get("iat")),
            "expires_at": _instant(payload["exp"]),
        },
    )
    return outstanding


def _instant(seconds: int | None) -> datetime | None:
    return None if seconds is None else datetime.fromtimestamp(seconds, tz=UTC)


def _active_user(user_id: Any):
    user = get_user_model().objects.filter(**{api_settings.USER_ID_FIELD: user_id}).first()
    if user is None or not api_settings.USER_AUTHENTICATION_RULE(user):
        raise AuthenticationFailed(
            "No active account found for the given token.", "no_active_account"
        )
    return user
