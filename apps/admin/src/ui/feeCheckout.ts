/** The decisions a fee checkout makes, apart from any screen.
 *
 * Kept as plain functions over injected calls so every branch is testable
 * without a browser, a gateway or React. The rules worth reading:
 *
 * - A failure is recorded on the server **only** when the student closed the
 *   checkout or the gateway declined. Nothing else is evidence that no money
 *   moved.
 * - If the gateway reported success but the verification call did not get an
 *   answer, the payment may well have gone through. That is reported as
 *   `unconfirmed`, never recorded as failed, and the student keeps the
 *   reference to quote.
 * - If the payment window could not load, the order is left open, so the next
 *   attempt resumes it instead of stacking another.
 */

import { ApiError } from "../api/client";
import type { FeePaymentOrder, GatewayResult } from "../api/feePayments";
import type { FeePayment } from "../api/student";
import { CheckoutEnded } from "./razorpayCheckout";

export type PayOutcome =
  | { kind: "paid"; payment: FeePayment }
  | { kind: "cancelled" }
  | { kind: "declined"; message: string }
  | { kind: "unconfirmed"; reference: string }
  | { kind: "error"; message: string };

export interface CheckoutCalls {
  openCheckout: (order: FeePaymentOrder) => Promise<GatewayResult>;
  verify: (paymentId: string, result: GatewayResult) => Promise<FeePayment>;
  fail: (paymentId: string, reason: string) => Promise<unknown>;
}

export interface DemoCalls {
  complete: (paymentId: string) => Promise<FeePayment>;
  fail: (paymentId: string, reason: string) => Promise<unknown>;
}

function messageOf(error: unknown): string {
  if (error instanceof ApiError) return error.userMessage;
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong. Please try again.";
}

/** Record a failure, without letting a failed record hide the real outcome. */
async function recordFailure(fail: CheckoutCalls["fail"], paymentId: string, reason: string) {
  try {
    await fail(paymentId, reason);
  } catch {
    // The order simply stays PENDING; the next attempt resumes it.
  }
}

/** A real gateway: open its checkout, then have the server verify the result. */
export async function settleWithCheckout(
  order: FeePaymentOrder,
  calls: CheckoutCalls,
): Promise<PayOutcome> {
  const paymentId = order.payment.id;

  let result: GatewayResult;
  try {
    result = await calls.openCheckout(order);
  } catch (error) {
    if (error instanceof CheckoutEnded && error.kind === "dismissed") {
      await recordFailure(calls.fail, paymentId, "Checkout closed by the student");
      return { kind: "cancelled" };
    }
    if (error instanceof CheckoutEnded && error.kind === "failed") {
      await recordFailure(calls.fail, paymentId, error.message);
      return { kind: "declined", message: error.message };
    }
    return { kind: "error", message: messageOf(error) };
  }

  try {
    return { kind: "paid", payment: await calls.verify(paymentId, result) };
  } catch (error) {
    // A 4xx is the server's verdict: it rejected the signature and has
    // already recorded the payment as failed.
    if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
      return { kind: "declined", message: error.userMessage };
    }
    // No verdict at all: the money may have moved. Say so; record nothing.
    return { kind: "unconfirmed", reference: order.payment.reference };
  }
}

/** The sandbox: the student confirmed the test payment. */
export async function completeDemo(order: FeePaymentOrder, calls: DemoCalls): Promise<PayOutcome> {
  try {
    return { kind: "paid", payment: await calls.complete(order.payment.id) };
  } catch (error) {
    return { kind: "error", message: messageOf(error) };
  }
}

/** The sandbox: the student backed out of the test payment. */
export async function cancelDemo(order: FeePaymentOrder, calls: DemoCalls): Promise<PayOutcome> {
  await recordFailure(calls.fail, order.payment.id, "Test payment cancelled by the student");
  return { kind: "cancelled" };
}
