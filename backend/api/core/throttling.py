"""Rate limits for the endpoints that accept a password or create an account.

Two independent limits guard sign-in, because they stop different attacks:

* per client IP: one machine trying many accounts (credential stuffing);
* per account: many machines trying one account (a distributed guess).

Rates are settings (`STCL_THROTTLE_*`), counted in the shared cache so every
gunicorn worker sees the same totals. A request over the limit gets 429 and a
Retry-After header; nothing about the account is revealed either way.
"""

from __future__ import annotations

import hashlib

from django.conf import settings
from rest_framework.throttling import SimpleRateThrottle


class _STCLThrottle(SimpleRateThrottle):
    """Reads its rate from settings when a request arrives.

    DRF's own classes copy the rate table once, at import, so a later settings
    change (an override in a test, say) never reaches them. A rate of None
    turns the limit off.
    """

    def get_rate(self):
        return settings.STCL_THROTTLE_RATES.get(self.scope)


class _IPThrottle(_STCLThrottle):
    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class LoginIPThrottle(_IPThrottle):
    scope = "login_ip"


class RegisterIPThrottle(_IPThrottle):
    scope = "register_ip"


class TokenRefreshIPThrottle(_IPThrottle):
    scope = "token_refresh_ip"


class LoginAccountThrottle(_STCLThrottle):
    """Counts attempts against the phone number being signed in to.

    The number is hashed into the key so phone numbers never sit in the cache
    table in clear. A request without one is left to the IP limit.
    """

    scope = "login_account"

    def get_cache_key(self, request, view):
        phone = request.data.get("phone") if hasattr(request.data, "get") else None
        if not isinstance(phone, str) or not phone.strip():
            return None
        digest = hashlib.sha256(phone.strip().encode()).hexdigest()[:32]
        return self.cache_format % {"scope": self.scope, "ident": digest}


LOGIN_THROTTLES = [LoginIPThrottle, LoginAccountThrottle]
