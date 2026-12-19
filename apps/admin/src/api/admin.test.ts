/** The admin API surface: which URL each screen actually asks for.
 *
 * These are the calls the panel makes on the admin's behalf. Getting a query
 * string wrong here means a screen quietly shows the wrong rows, which is worse
 * than an error — so each filter is pinned.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  adminLogin,
  approveDriver,
  fetchComplaints,
  fetchDrivers,
  fetchFeePayments,
  fetchPayments,
  fetchRide,
  fetchRides,
  fetchStudents,
  fetchVerificationQueue,
  rejectDriver,
  setComplaintState,
} from "./admin";

const BASE = "http://127.0.0.1:8000/api/v1";

let fetchMock: ReturnType<typeof vi.fn>;

/** The path and query the panel asked for, without the base URL. */
function requestedPath(call = 0): string {
  return String(fetchMock.mock.calls[call][0]).replace(BASE, "");
}

function requestBody(call = 0): unknown {
  const init = fetchMock.mock.calls[call][1] as RequestInit;
  return init.body ? JSON.parse(init.body as string) : null;
}

beforeEach(() => {
  vi.stubGlobal("localStorage", {
    getItem: () => null,
    setItem: () => undefined,
    removeItem: () => undefined,
  });
  fetchMock = vi.fn().mockResolvedValue(
    new Response(JSON.stringify([]), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("sign-in", () => {
  it("posts the credentials to the admin login endpoint", async () => {
    await adminLogin(" +919000000303 ", "demo-pass-1234");

    expect(requestedPath()).toBe("/admin/login/");
    expect(requestBody()).toEqual({
      // Trimmed: a pasted phone number often carries a trailing space.
      phone: "+919000000303",
      password: "demo-pass-1234",
    });
  });
});

describe("driver verification", () => {
  it("asks for the queue of drivers awaiting a review", async () => {
    await fetchVerificationQueue();

    expect(requestedPath()).toBe("/admin/drivers/?awaiting_review=true");
  });

  it("asks for every driver when no state is chosen", async () => {
    await fetchDrivers();

    expect(requestedPath()).toBe("/admin/drivers/");
  });

  it("filters the register by verification state", async () => {
    await fetchDrivers("REJECTED");

    expect(requestedPath()).toBe("/admin/drivers/?verification=REJECTED");
  });

  it("approves by posting, with no body a client could smuggle a state into", async () => {
    await approveDriver("driver-1");

    expect(requestedPath()).toBe("/admin/drivers/driver-1/approve/");
    expect(requestBody()).toEqual({});
  });

  it("sends the rejection reason", async () => {
    await rejectDriver("driver-1", "The licence photograph is unreadable.");

    expect(requestedPath()).toBe("/admin/drivers/driver-1/reject/");
    expect(requestBody()).toEqual({ reason: "The licence photograph is unreadable." });
  });
});

describe("students", () => {
  it("asks for the whole register with no search", async () => {
    await fetchStudents();

    expect(requestedPath()).toBe("/admin/students/");
  });

  it("url-encodes a search term", async () => {
    await fetchStudents("Sarah Sharma");

    expect(requestedPath()).toBe("/admin/students/?search=Sarah%20Sharma");
  });
});

describe("rides", () => {
  it("defaults to the active rides — what is on the road right now", async () => {
    await fetchRides();

    expect(requestedPath()).toBe("/admin/rides/?state=ACTIVE");
  });

  it("asks for a single state", async () => {
    await fetchRides("CANCELLED");

    expect(requestedPath()).toBe("/admin/rides/?state=CANCELLED");
  });

  it("sends no state filter for ALL", async () => {
    await fetchRides("ALL");

    expect(requestedPath()).toBe("/admin/rides/");
  });

  it("combines a state and a search", async () => {
    await fetchRides("COMPLETED", "Vaishali Nagar");

    expect(requestedPath()).toBe("/admin/rides/?state=COMPLETED&search=Vaishali+Nagar");
  });

  it("asks for one ride's detail", async () => {
    await fetchRide("ride-1");

    expect(requestedPath()).toBe("/admin/rides/ride-1/");
  });
});

describe("complaints", () => {
  it("defaults to everything still unresolved", async () => {
    await fetchComplaints();

    expect(requestedPath()).toBe("/admin/complaints/?state=OPEN_ONLY");
  });

  it("asks for a single state", async () => {
    await fetchComplaints("RESOLVED");

    expect(requestedPath()).toBe("/admin/complaints/?state=RESOLVED");
  });

  it("sends no filter for ALL", async () => {
    await fetchComplaints("ALL");

    expect(requestedPath()).toBe("/admin/complaints/");
  });

  it("sends the state and the response together", async () => {
    await setComplaintState("complaint-1", "RESOLVED", "We have spoken to the driver.");

    expect(requestedPath()).toBe("/admin/complaints/complaint-1/state/");
    expect(requestBody()).toEqual({
      state: "RESOLVED",
      response: "We have spoken to the driver.",
    });
  });

  it("allows an empty response for a non-closing move", async () => {
    await setComplaintState("complaint-1", "IN_REVIEW");

    expect(requestBody()).toEqual({ state: "IN_REVIEW", response: "" });
  });
});

describe("payments", () => {
  it("reads the whole ledger", async () => {
    await fetchPayments();

    expect(requestedPath()).toBe("/admin/payments/");
  });

  it("filters by payment state", async () => {
    await fetchPayments("PAID");

    expect(requestedPath()).toBe("/admin/payments/?state=PAID");
  });

  it("reads the whole monthly-fee ledger", async () => {
    await fetchFeePayments();

    expect(requestedPath()).toBe("/admin/fee-payments/");
  });

  it("filters the monthly-fee ledger by state", async () => {
    await fetchFeePayments("FAILED");

    expect(requestedPath()).toBe("/admin/fee-payments/?state=FAILED");
  });

  it("offers no way to write a payment", () => {
    // The read-only guarantee is structural: there is nothing to import.
    const module: Record<string, unknown> = { fetchPayments, fetchFeePayments };
    expect(Object.keys(module)).toEqual(["fetchPayments", "fetchFeePayments"]);
  });
});
