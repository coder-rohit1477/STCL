"""The development payment provider.

Used when no Razorpay key is configured. It issues order ids locally and signs
results with the project's own secret using **Razorpay's exact signature
scheme**, so:

* the server-side verification path is real code, fully exercised
* a client cannot mark a payment paid by asserting success — it must present a
  signature that verifies
* nothing is ever described to the user as a real payment

`sign()` exists so a test or a demo client can produce a valid signature. In a
real deployment that function is the gateway's job, which is exactly why it
lives only in this provider.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from payments.providers.base import (
    Order,
    check_signature,
    expected_signature,
)


class SandboxProvider:
    """A local stand-in for a gateway. Never handles money."""

    name = "SANDBOX"
    is_sandbox = True

    def __init__(self, secret: str) -> None:
        self._secret = secret

    def create_order(self, *, amount: Decimal, currency: str, receipt: str) -> Order:
        return Order(
            order_id=f"order_sbx_{uuid.uuid4().hex[:18]}",
            amount_minor=int(amount * 100),
            currency=currency,
            # Deliberately not a secret: this is what a checkout would receive.
            public_key="rzp_test_sandbox",
            provider=self.name,
            is_sandbox=True,
        )

    def verify(self, *, order_id: str, payment_id: str, signature: str) -> None:
        check_signature(
            order_id=order_id,
            payment_id=payment_id,
            signature=signature,
            secret=self._secret,
        )

    # -- development helper -------------------------------------------------

    def sign(self, *, order_id: str, payment_id: str) -> str:
        """Produce the signature a gateway would return.

        Only the sandbox provider has this. It is how a demo completes a payment
        without a real checkout, and it keeps `verify()` honest — the signature
        still has to be right.
        """
        return expected_signature(order_id=order_id, payment_id=payment_id, secret=self._secret)
