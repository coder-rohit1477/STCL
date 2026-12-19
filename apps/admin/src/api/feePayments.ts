/** Paying a monthly fee statement.
 *
 * Kept apart from `student.ts`, whose calls are read-only and carry no
 * identifier. Paying has to name a statement or a payment, so these take ids,
 * but only ids the backend itself issued in an earlier response. The backend
 * resolves each one inside the caller's own statements, so an id that is not
 * theirs answers 404.
 *
 * **No call here sends an amount.** The amount is the statement's, decided on
 * the server; the portal only ever displays what it was told.
 */

import { apiPost } from "./client";
import type { FeePayment } from "./student";

/** What the backend returns to open a checkout. */
export interface FeePaymentOrder {
  payment: FeePayment;
  order_id: string;
  amount_minor: number;
  currency: string;
  /** The gateway's publishable key. Never a secret. */
  public_key: string;
  provider: "SANDBOX" | "RAZORPAY" | string;
  is_sandbox: boolean;
  /** True only with the sandbox provider: offer a test completion. */
  demo_completion_available: boolean;
  period_label: string;
}

/** What Razorpay's checkout hands back on success, to be verified server-side. */
export interface GatewayResult {
  razorpay_payment_id: string;
  razorpay_order_id: string;
  razorpay_signature: string;
}

export const startFeePayment = (statementId: string) =>
  apiPost<FeePaymentOrder>(`/student/fees/${encodeURIComponent(statementId)}/pay/`);

export const verifyFeePayment = (paymentId: string, result: GatewayResult) =>
  apiPost<FeePayment>(`/student/fee-payments/${encodeURIComponent(paymentId)}/verify/`, {
    razorpay_payment_id: result.razorpay_payment_id,
    razorpay_signature: result.razorpay_signature,
  });

export const failFeePayment = (paymentId: string, reason: string) =>
  apiPost<FeePayment>(`/student/fee-payments/${encodeURIComponent(paymentId)}/fail/`, {
    reason,
  });

export const completeDemoFeePayment = (paymentId: string) =>
  apiPost<FeePayment>(`/student/fee-payments/${encodeURIComponent(paymentId)}/demo-complete/`);
