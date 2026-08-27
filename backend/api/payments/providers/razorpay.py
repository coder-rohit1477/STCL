"""The real Razorpay provider.

Deliberately dependency-free: order creation is one authenticated POST to
Razorpay's Orders API, and verification is HMAC-SHA256, which the standard
library already does. Adding the `razorpay` SDK would buy nothing here and would
be one more unverifiable dependency.

**Status: unverified against live Razorpay.** No API key is available in this
environment, so this class has never completed a real order. Its signature
verification is unit-tested (that logic is identical to the sandbox provider's,
and is what actually protects the endpoint); its HTTP call is not. Configure
`RAZORPAY_KEY_ID`/`RAZORPAY_KEY_SECRET` in test mode to exercise it.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from decimal import Decimal

from payments.providers.base import Order, PaymentProviderError, check_signature

ORDERS_URL = "https://api.razorpay.com/v1/orders"
TIMEOUT_SECONDS = 15


class RazorpayProvider:
    """Razorpay in **test mode only**. This project never uses live keys."""

    name = "RAZORPAY"

    def __init__(self, key_id: str, key_secret: str) -> None:
        self._key_id = key_id
        self._key_secret = key_secret

    @property
    def is_sandbox(self) -> bool:
        """Razorpay test keys are prefixed `rzp_test_`.

        A live key would make this False, and `payments.providers.get_provider`
        refuses to build the provider at all in that case — this prototype must
        never touch real money.
        """
        return self._key_id.startswith("rzp_test_")

    def create_order(self, *, amount: Decimal, currency: str, receipt: str) -> Order:
        body = json.dumps(
            {
                # Razorpay works in the smallest currency unit.
                "amount": int(amount * 100),
                "currency": currency,
                "receipt": receipt,
                "payment_capture": 1,
            }
        ).encode()

        credentials = base64.b64encode(f"{self._key_id}:{self._key_secret}".encode()).decode()
        request = urllib.request.Request(
            ORDERS_URL,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Basic {credentials}",
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                payload = json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            detail = error.read().decode()[:200]
            raise PaymentProviderError(
                f"Razorpay refused the order ({error.code}): {detail}"
            ) from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise PaymentProviderError(
                "Could not reach Razorpay. Check connectivity and keys."
            ) from error

        return Order(
            order_id=payload["id"],
            amount_minor=payload["amount"],
            currency=payload["currency"],
            # The key id is publishable; the secret never leaves the server.
            public_key=self._key_id,
            provider=self.name,
            is_sandbox=self.is_sandbox,
        )

    def verify(self, *, order_id: str, payment_id: str, signature: str) -> None:
        check_signature(
            order_id=order_id,
            payment_id=payment_id,
            signature=signature,
            secret=self._key_secret,
        )
