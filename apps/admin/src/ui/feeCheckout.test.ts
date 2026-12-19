/** Every way a fee checkout can end, and what each one records. */

import { describe, expect, it, vi } from "vitest";
import { ApiError, NetworkError } from "../api/client";
import type { FeePaymentOrder, GatewayResult } from "../api/feePayments";
import type { FeePayment } from "../api/student";
import { cancelDemo, completeDemo, settleWithCheckout } from "./feeCheckout";
import { CheckoutEnded } from "./razorpayCheckout";

const payment: FeePayment = {
  id: "pay-uuid",
  amount: "4000.00",
  currency: "INR",
  method: "UPI",
  method_label: "UPI",
  state: "PENDING",
  state_label: "Pending",
  reference: "AB12CD34",
  is_sandbox: true,
  failure_reason: "",
  created_at: "2026-12-01T10:00:00+05:30",
  paid_at: null,
  refunded_at: null,
};

const order: FeePaymentOrder = {
  payment,
  order_id: "order_1",
  amount_minor: 400000,
  currency: "INR",
  public_key: "rzp_test_x",
  provider: "RAZORPAY",
  is_sandbox: true,
  demo_completion_available: false,
  period_label: "2026-12",
};

const gateway: GatewayResult = {
  razorpay_payment_id: "pay_1",
  razorpay_order_id: "order_1",
  razorpay_signature: "sig",
};

const paid: FeePayment = { ...payment, state: "PAID", state_label: "Paid" };

function calls(overrides: Partial<Parameters<typeof settleWithCheckout>[1]> = {}) {
  return {
    openCheckout: vi.fn().mockResolvedValue(gateway),
    verify: vi.fn().mockResolvedValue(paid),
    fail: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
}

describe("settleWithCheckout", () => {
  it("sends the gateway's result to the server and reports paid", async () => {
    const c = calls();

    const outcome = await settleWithCheckout(order, c);

    expect(outcome).toEqual({ kind: "paid", payment: paid });
    expect(c.verify).toHaveBeenCalledWith("pay-uuid", gateway);
    expect(c.fail).not.toHaveBeenCalled();
  });

  it("records a closed window as a failure and reports cancelled", async () => {
    const c = calls({
      openCheckout: vi.fn().mockRejectedValue(new CheckoutEnded("dismissed", "closed")),
    });

    expect(await settleWithCheckout(order, c)).toEqual({ kind: "cancelled" });
    expect(c.fail).toHaveBeenCalledWith("pay-uuid", "Checkout closed by the student");
    expect(c.verify).not.toHaveBeenCalled();
  });

  it("records a decline with the gateway's reason", async () => {
    const c = calls({
      openCheckout: vi.fn().mockRejectedValue(new CheckoutEnded("failed", "Card declined")),
    });

    expect(await settleWithCheckout(order, c)).toEqual({
      kind: "declined",
      message: "Card declined",
    });
    expect(c.fail).toHaveBeenCalledWith("pay-uuid", "Card declined");
  });

  it("leaves the order open when the payment window cannot load", async () => {
    const c = calls({
      openCheckout: vi
        .fn()
        .mockRejectedValue(new CheckoutEnded("unavailable", "Could not reach the provider.")),
    });

    expect(await settleWithCheckout(order, c)).toEqual({
      kind: "error",
      message: "Could not reach the provider.",
    });
    expect(c.fail).not.toHaveBeenCalled();
  });

  it("reports the server's rejection of a signature as declined", async () => {
    const c = calls({
      verify: vi
        .fn()
        .mockRejectedValue(new ApiError(400, "rejected", { signature: ["Signature mismatch."] })),
    });

    const outcome = await settleWithCheckout(order, c);

    expect(outcome.kind).toBe("declined");
    // The server already recorded it; the portal must not record it twice.
    expect(c.fail).not.toHaveBeenCalled();
  });

  it("never records a failure when the money may have moved", async () => {
    const c = calls({ verify: vi.fn().mockRejectedValue(new NetworkError(new TypeError("down"))) });

    expect(await settleWithCheckout(order, c)).toEqual({
      kind: "unconfirmed",
      reference: "AB12CD34",
    });
    expect(c.fail).not.toHaveBeenCalled();
  });

  it("treats a server error during verification as unconfirmed too", async () => {
    const c = calls({ verify: vi.fn().mockRejectedValue(new ApiError(502, "bad gateway")) });

    expect((await settleWithCheckout(order, c)).kind).toBe("unconfirmed");
    expect(c.fail).not.toHaveBeenCalled();
  });

  it("still reports cancelled if recording the failure itself fails", async () => {
    const c = calls({
      openCheckout: vi.fn().mockRejectedValue(new CheckoutEnded("dismissed", "closed")),
      fail: vi.fn().mockRejectedValue(new NetworkError(new TypeError("down"))),
    });

    expect(await settleWithCheckout(order, c)).toEqual({ kind: "cancelled" });
  });
});

describe("sandbox", () => {
  const demoOrder = { ...order, provider: "SANDBOX", demo_completion_available: true };

  it("completes a test payment", async () => {
    const complete = vi.fn().mockResolvedValue(paid);

    expect(await completeDemo(demoOrder, { complete, fail: vi.fn() })).toEqual({
      kind: "paid",
      payment: paid,
    });
    expect(complete).toHaveBeenCalledWith("pay-uuid");
  });

  it("reports a failed completion with the server's message", async () => {
    const complete = vi
      .fn()
      .mockRejectedValue(new ApiError(400, "x", { detail: "This statement has already been paid." }));

    expect(await completeDemo(demoOrder, { complete, fail: vi.fn() })).toEqual({
      kind: "error",
      message: "This statement has already been paid.",
    });
  });

  it("records a cancelled test payment", async () => {
    const fail = vi.fn().mockResolvedValue(undefined);

    expect(await cancelDemo(demoOrder, { complete: vi.fn(), fail })).toEqual({
      kind: "cancelled",
    });
    expect(fail).toHaveBeenCalledWith("pay-uuid", "Test payment cancelled by the student");
  });
});
