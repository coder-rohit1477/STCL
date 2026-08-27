"""Provider selection.

Razorpay when a **test** key is configured, the sandbox provider otherwise. A
live key is refused outright: this is a university prototype and must never move
real money.
"""

from __future__ import annotations

from functools import lru_cache

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from payments.providers.base import (
    Order,
    PaymentProvider,
    PaymentProviderError,
    SignatureInvalid,
    check_signature,
    expected_signature,
)
from payments.providers.razorpay import RazorpayProvider
from payments.providers.sandbox import SandboxProvider

__all__ = [
    "Order",
    "PaymentProvider",
    "PaymentProviderError",
    "RazorpayProvider",
    "SandboxProvider",
    "SignatureInvalid",
    "check_signature",
    "expected_signature",
    "get_provider",
    "sandbox_provider",
]


def _build() -> PaymentProvider:
    key_id = settings.RAZORPAY_KEY_ID
    key_secret = settings.RAZORPAY_KEY_SECRET

    if key_id and key_secret:
        if not key_id.startswith("rzp_test_"):
            raise ImproperlyConfigured(
                "RAZORPAY_KEY_ID is not a test key. STCL is a prototype and "
                "refuses to run against live Razorpay credentials."
            )
        return RazorpayProvider(key_id, key_secret)

    return SandboxProvider(settings.SECRET_KEY)


@lru_cache(maxsize=1)
def _cached() -> PaymentProvider:
    return _build()


def get_provider() -> PaymentProvider:
    """The configured provider.

    Cached, but the cache is bypassed under test settings overrides so a test
    can flip between providers.
    """
    if getattr(settings, "PAYMENTS_PROVIDER_CACHE", True):
        return _cached()
    return _build()


def sandbox_provider() -> SandboxProvider | None:
    """The sandbox provider, when that is what is in use.

    Used by the demo-completion endpoint, which only exists in sandbox mode.
    """
    provider = get_provider()
    return provider if isinstance(provider, SandboxProvider) else None
