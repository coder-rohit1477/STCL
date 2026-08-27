"""The payment provider seam.

One interface, two implementations. Gateway-specific code lives behind this
boundary so the ride and subscription domains never import a gateway.

Both providers use the **same verification scheme** — HMAC-SHA256 over
`order_id|payment_id`, compared in constant time — so the security-critical path
is exercised identically whether a real Razorpay key is configured or not. The
sandbox provider is not a bypass: a forged or absent signature is rejected there
exactly as it would be in production.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class PaymentProviderError(RuntimeError):
    """The gateway could not be reached, or refused the request."""


class SignatureInvalid(ValueError):
    """The signature did not match. The payment must not be marked paid."""


@dataclass(frozen=True)
class Order:
    """What a provider returns when an order is opened."""

    order_id: str
    amount_minor: int
    currency: str
    #: The publishable key a client needs to open a checkout. Never a secret.
    public_key: str
    provider: str
    is_sandbox: bool


class PaymentProvider(Protocol):
    """What the payment service needs from a gateway."""

    name: str
    is_sandbox: bool

    def create_order(self, *, amount: Decimal, currency: str, receipt: str) -> Order: ...

    def verify(self, *, order_id: str, payment_id: str, signature: str) -> None:
        """Raise `SignatureInvalid` unless the signature is authentic."""
        ...


def expected_signature(*, order_id: str, payment_id: str, secret: str) -> str:
    """Razorpay's signature: HMAC-SHA256 of "order_id|payment_id"."""
    payload = f"{order_id}|{payment_id}".encode()
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def check_signature(*, order_id: str, payment_id: str, signature: str, secret: str) -> None:
    """Constant-time signature check shared by both providers."""
    if not (order_id and payment_id and signature):
        raise SignatureInvalid("Order id, payment id and signature are all required.")

    expected = expected_signature(order_id=order_id, payment_id=payment_id, secret=secret)
    if not hmac.compare_digest(expected, signature):
        raise SignatureInvalid("The payment signature did not match.")
