/** The paying calls: which path each one hits, and what each may carry.
 *
 * The property that matters most: **no call sends an amount**. The fee is the
 * server's, so a body naming one would be a bug even though the server ignores it.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  completeDemoFeePayment,
  failFeePayment,
  startFeePayment,
  verifyFeePayment,
} from "./feePayments";

const BASE = "http://127.0.0.1:8000/api/v1";
const STATEMENT = "11111111-2222-3333-4444-555555555555";
const PAYMENT = "66666666-7777-8888-9999-000000000000";

let fetchMock: ReturnType<typeof vi.fn>;

const url = (call = 0) => String(fetchMock.mock.calls[call][0]).replace(BASE, "");
const init = (call = 0) => fetchMock.mock.calls[call][1] as RequestInit;
const body = (call = 0) => JSON.parse(String(init(call).body)) as Record<string, unknown>;

beforeEach(() => {
  vi.stubGlobal("localStorage", {
    getItem: () => "test-access-token",
    setItem: () => undefined,
    removeItem: () => undefined,
  });
  fetchMock = vi
    .fn()
    .mockImplementation(() =>
      Promise.resolve(new Response("{}", { headers: { "Content-Type": "application/json" } })),
    );
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

describe("fee payment calls", () => {
  it("starts a payment for a statement with an empty body", async () => {
    await startFeePayment(STATEMENT);

    expect(url()).toBe(`/student/fees/${STATEMENT}/pay/`);
    expect(init().method).toBe("POST");
    expect(body()).toEqual({});
  });

  it("sends only the gateway id and signature to verify", async () => {
    await verifyFeePayment(PAYMENT, {
      razorpay_payment_id: "pay_1",
      razorpay_order_id: "order_1",
      razorpay_signature: "sig",
    });

    expect(url()).toBe(`/student/fee-payments/${PAYMENT}/verify/`);
    expect(body()).toEqual({ razorpay_payment_id: "pay_1", razorpay_signature: "sig" });
  });

  it("sends a reason when a checkout ends without paying", async () => {
    await failFeePayment(PAYMENT, "Checkout closed");

    expect(url()).toBe(`/student/fee-payments/${PAYMENT}/fail/`);
    expect(body()).toEqual({ reason: "Checkout closed" });
  });

  it("completes a sandbox payment with an empty body", async () => {
    await completeDemoFeePayment(PAYMENT);

    expect(url()).toBe(`/student/fee-payments/${PAYMENT}/demo-complete/`);
    expect(body()).toEqual({});
  });

  it("never sends an amount, and never a query string", async () => {
    await startFeePayment(STATEMENT);
    await verifyFeePayment(PAYMENT, {
      razorpay_payment_id: "p",
      razorpay_order_id: "o",
      razorpay_signature: "s",
    });
    await failFeePayment(PAYMENT, "r");
    await completeDemoFeePayment(PAYMENT);

    for (let call = 0; call < fetchMock.mock.calls.length; call += 1) {
      expect(url(call)).not.toContain("?");
      expect(Object.keys(body(call))).not.toContain("amount");
      expect(Object.keys(body(call))).not.toContain("state");
    }
  });

  it("escapes an id so it cannot add path segments", async () => {
    await startFeePayment("../../admin/payments");

    expect(url()).toBe("/student/fees/..%2F..%2Fadmin%2Fpayments/pay/");
  });
});
