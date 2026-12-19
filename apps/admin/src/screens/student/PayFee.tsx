/** The "Pay" control on an unpaid statement, and what it says afterwards.
 *
 * The amount on the button is the statement's payable amount as the backend
 * stored it; the portal sends none. What happens on click depends on which
 * provider the backend reports:
 *
 * - **Sandbox** (the demo): a confirmation that says plainly no money moves,
 *   then a test completion the server verifies like any other payment.
 * - **Razorpay** (test keys configured): Razorpay's own checkout window; its
 *   result goes to the server, which alone decides whether the fee is paid.
 *
 * The branching itself lives in `ui/feeCheckout.ts`, where it is unit tested.
 */

import { useState } from "react";
import { ApiError } from "../../api/client";
import {
  completeDemoFeePayment,
  failFeePayment,
  type FeePaymentOrder,
  startFeePayment,
  verifyFeePayment,
} from "../../api/feePayments";
import type { FeeStatement } from "../../api/student";
import { cancelDemo, completeDemo, type PayOutcome, settleWithCheckout } from "../../ui/feeCheckout";
import { openRazorpayCheckout } from "../../ui/razorpayCheckout";
import { formatAmount } from "../../ui/studentView";

type Step =
  | { name: "idle" }
  | { name: "busy"; label: string }
  | { name: "confirm-demo"; order: FeePaymentOrder }
  | { name: "done"; outcome: PayOutcome };

const demoCalls = { complete: completeDemoFeePayment, fail: failFeePayment };
const checkoutCalls = {
  openCheckout: (order: FeePaymentOrder) => openRazorpayCheckout(order),
  verify: verifyFeePayment,
  fail: failFeePayment,
};

export function PayFee({
  statement,
  onSettled,
}: {
  statement: FeeStatement;
  /** Re-read the statements, so the payment row and "Paid" appear. */
  onSettled: () => void;
}) {
  const [step, setStep] = useState<Step>({ name: "idle" });
  const amount = formatAmount(statement.payable_amount);

  const finish = (outcome: PayOutcome) => {
    setStep({ name: "done", outcome });
    onSettled();
  };

  async function begin() {
    setStep({ name: "busy", label: "Opening payment…" });
    let order: FeePaymentOrder;
    try {
      order = await startFeePayment(statement.id);
    } catch (error) {
      const message =
        error instanceof ApiError ? error.userMessage : "Could not start the payment. Try again.";
      setStep({ name: "done", outcome: { kind: "error", message } });
      return;
    }

    if (order.demo_completion_available) {
      setStep({ name: "confirm-demo", order });
      return;
    }
    setStep({ name: "busy", label: "Waiting for the payment window…" });
    finish(await settleWithCheckout(order, checkoutCalls));
  }

  async function confirmDemo(order: FeePaymentOrder) {
    setStep({ name: "busy", label: "Completing test payment…" });
    finish(await completeDemo(order, demoCalls));
  }

  async function backOut(order: FeePaymentOrder) {
    setStep({ name: "busy", label: "Cancelling…" });
    finish(await cancelDemo(order, demoCalls));
  }

  if (step.name === "busy") {
    return (
      <div className="pay-fee">
        <button type="button" disabled>
          {step.label}
        </button>
      </div>
    );
  }

  if (step.name === "confirm-demo") {
    return (
      <div className="pay-fee">
        <div className="banner banner-warn" role="status">
          <span>
            <strong>Test payment.</strong> This deployment uses the demo payment provider, so no
            money moves. The payment is still verified by the server exactly like a real one.
          </span>
        </div>
        <div className="pay-fee-actions">
          <button type="button" onClick={() => void confirmDemo(step.order)}>
            Complete test payment of {amount}
          </button>
          <button type="button" className="secondary" onClick={() => void backOut(step.order)}>
            Cancel
          </button>
        </div>
      </div>
    );
  }

  const outcome = step.name === "done" ? step.outcome : null;
  if (outcome?.kind === "paid") {
    return (
      <div className="pay-fee">
        <div className="banner banner-ok" role="status">
          <span>
            <strong>Paid.</strong> {formatAmount(outcome.payment.amount)} received
            {outcome.payment.is_sandbox ? " (test payment)" : ""}. Reference{" "}
            <span className="mono">{outcome.payment.reference}</span>.
          </span>
        </div>
      </div>
    );
  }

  // Money may already have moved: offer a re-read, never a second payment.
  if (outcome?.kind === "unconfirmed") {
    return (
      <div className="pay-fee">
        <OutcomeNotice outcome={outcome} />
        <div className="pay-fee-actions">
          <button type="button" className="secondary" onClick={onSettled}>
            Check again
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="pay-fee">
      {outcome && <OutcomeNotice outcome={outcome} />}
      {!statement.is_paid && (
        <div className="pay-fee-actions">
          <button type="button" onClick={() => void begin()}>
            {outcome ? `Try again: pay ${amount}` : `Pay ${amount}`}
          </button>
        </div>
      )}
    </div>
  );
}

function OutcomeNotice({ outcome }: { outcome: Exclude<PayOutcome, { kind: "paid" }> }) {
  switch (outcome.kind) {
    case "cancelled":
      return (
        <div className="banner banner-warn" role="status">
          <span>Payment cancelled. Nothing was charged.</span>
        </div>
      );
    case "declined":
      return (
        <div className="banner banner-alert" role="alert">
          <span>
            <strong>Payment not completed.</strong> {outcome.message}
          </span>
        </div>
      );
    case "unconfirmed":
      return (
        <div className="banner banner-warn" role="alert">
          <span>
            <strong>We could not confirm this payment yet.</strong> If money left your account, do
            not pay again: it will show here once confirmed. Quote reference{" "}
            <span className="mono">{outcome.reference}</span> if you contact support.
          </span>
        </div>
      );
    case "error":
      return (
        <div className="banner banner-alert" role="alert">
          <span>{outcome.message}</span>
        </div>
      );
  }
}
