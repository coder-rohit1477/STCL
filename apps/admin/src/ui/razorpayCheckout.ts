/** Razorpay Standard Checkout, loaded on demand.
 *
 * The script is fetched only when a student actually pays with a real gateway
 * configured, so the sandbox demo and every other screen never contact
 * Razorpay. The checkout runs in Razorpay's own iframe: card and UPI details
 * are entered there and never pass through STCL's code.
 *
 * The result is **not** trusted here. It is a payment id and a signature that
 * the caller sends to the backend, which verifies the signature with the secret
 * the browser never sees. Only that verification marks a fee paid.
 */

import type { FeePaymentOrder, GatewayResult } from "../api/feePayments";

const SCRIPT_URL = "https://checkout.razorpay.com/v1/checkout.js";

/** Why a checkout ended without a payment. `dismissed` is the student's own
 *  choice; the others come from the gateway or the network. */
export class CheckoutEnded extends Error {
  readonly kind: "dismissed" | "failed" | "unavailable";

  constructor(kind: CheckoutEnded["kind"], message: string) {
    super(message);
    this.name = "CheckoutEnded";
    this.kind = kind;
  }
}

interface RazorpayInstance {
  open(): void;
  on(event: "payment.failed", handler: (response: { error?: { description?: string } }) => void): void;
}

type RazorpayConstructor = new (options: Record<string, unknown>) => RazorpayInstance;

declare global {
  interface Window {
    Razorpay?: RazorpayConstructor;
  }
}

let loading: Promise<RazorpayConstructor> | null = null;

function loadScript(): Promise<RazorpayConstructor> {
  if (window.Razorpay) return Promise.resolve(window.Razorpay);
  if (loading) return loading;

  loading = new Promise<RazorpayConstructor>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT_URL;
    script.async = true;
    script.onload = () => {
      if (window.Razorpay) resolve(window.Razorpay);
      else reject(new CheckoutEnded("unavailable", "The payment window did not load."));
    };
    script.onerror = () => {
      loading = null; // let a later attempt retry the download
      reject(
        new CheckoutEnded(
          "unavailable",
          "Could not reach the payment provider. Check your connection and try again.",
        ),
      );
    };
    document.head.appendChild(script);
  });
  return loading;
}

export interface CheckoutPrefill {
  name?: string;
  contact?: string;
  email?: string;
}

/** Open the checkout for an order; resolves with the gateway's result. */
export async function openRazorpayCheckout(
  order: FeePaymentOrder,
  prefill: CheckoutPrefill = {},
): Promise<GatewayResult> {
  const Razorpay = await loadScript();

  return new Promise<GatewayResult>((resolve, reject) => {
    // A declined attempt does not end the checkout: Razorpay keeps its window
    // open so the student can retry, and a retry can still succeed. Ending the
    // flow on the first decline would drop that later success: money taken,
    // bill still open. So a decline is remembered, and the flow ends only on
    // success or when the student closes the window.
    let lastDecline: string | null = null;

    const checkout = new Razorpay({
      key: order.public_key,
      order_id: order.order_id,
      amount: order.amount_minor,
      currency: order.currency,
      name: "STCL",
      description: `Monthly commute fee ${order.period_label}`,
      prefill,
      theme: { color: "#3157e0" },
      handler: (response: GatewayResult) => resolve(response),
      modal: {
        ondismiss: () =>
          reject(
            lastDecline === null
              ? new CheckoutEnded("dismissed", "Payment window closed.")
              : new CheckoutEnded("failed", lastDecline),
          ),
      },
    });
    checkout.on("payment.failed", (response) => {
      lastDecline = response.error?.description || "The payment was declined.";
    });
    checkout.open();
  });
}
