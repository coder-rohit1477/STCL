/** Presentation helpers for the student portal.
 *
 * The rule these tests exist to protect: **the portal renders what the backend
 * decided and derives nothing of its own.** So the interesting assertions are
 * negative — given a base fee and a reduction rate, no helper here produces the
 * discounted amount, because working that out is the fee engine's job and its
 * answer is already stored on the statement.
 *
 * The other rule is that a missing amount is never rendered as zero. Telling a
 * student they owe ₹0 when the truth is that we have no figure would be a
 * false statement about their bill.
 */

import { describe, expect, it } from "vitest";
import type { FeeBreakdown } from "../api/student";
import { rupees, rupeesShort } from "./format";
import {
  AMOUNT_UNAVAILABLE,
  formatAmount,
  hasAmount,
  kilometres,
  monthName,
  occupancy,
  ratePercent,
  ruleRows,
  weekdayLine,
} from "./studentView";

// --- occupancy --------------------------------------------------------------

describe("occupancy", () => {
  it("shows the two numbers the backend sent", () => {
    expect(occupancy({ occupied_seats: 8, seat_capacity: 10 })).toBe("8 / 10");
  });

  it("shows a full cab without editorialising", () => {
    expect(occupancy({ occupied_seats: 10, seat_capacity: 10 })).toBe("10 / 10");
  });

  it("shows an empty cab as zero rather than hiding it", () => {
    expect(occupancy({ occupied_seats: 0, seat_capacity: 8 })).toBe("0 / 8");
  });

  it("does not compute free seats", async () => {
    // How many seats remain is an assignment decision and belongs to the
    // service that made the assignment, so no such helper is exported.
    const module = await import("./studentView");
    expect(module).not.toHaveProperty("availableSeats");
    expect(module).not.toHaveProperty("freeSeats");
    expect(module).not.toHaveProperty("remainingSeats");
  });
});

// --- money ------------------------------------------------------------------

describe("financial values are never fabricated", () => {
  it("renders a persisted amount exactly as sent", () => {
    expect(formatAmount("2000.00")).toBe(rupees("2000.00"));
    expect(formatAmount("2000.00")).toContain("2,000.00");
  });

  it("says an amount is unavailable rather than showing zero", () => {
    expect(formatAmount(null)).toBe(AMOUNT_UNAVAILABLE);
    expect(formatAmount(undefined)).toBe(AMOUNT_UNAVAILABLE);
    expect(formatAmount("")).toBe(AMOUNT_UNAVAILABLE);
  });

  it("never renders a missing amount as a rupee figure", () => {
    for (const missing of [null, undefined, ""]) {
      expect(formatAmount(missing)).not.toContain("₹");
      expect(formatAmount(missing)).not.toBe("₹0");
      expect(formatAmount(missing)).not.toBe("₹0.00");
    }
  });

  it("is why rupeesShort must not be used for a student amount", () => {
    // Pinned as the reason the rule exists: `rupeesShort` fabricates a zero for
    // a missing value, which is correct for an admin revenue tile where zero is
    // a real aggregate, and wrong for a bill where it is not.
    expect(rupeesShort(null)).toBe("₹0");
    expect(formatAmount(null)).not.toBe(rupeesShort(null));
  });

  it("does not re-round a persisted amount", () => {
    expect(formatAmount("1234.56")).toContain("1,234.56");
    expect(formatAmount("0.01")).toContain("0.01");
  });

  it("hasAmount distinguishes a real zero from a missing value", () => {
    expect(hasAmount("0.00")).toBe(true);
    expect(hasAmount(null)).toBe(false);
    expect(hasAmount("")).toBe(false);
  });
});

describe("no fee is ever calculated here", () => {
  it("does not derive a payable amount from a base fee and a rate", async () => {
    const module = await import("./studentView");
    const outputs: string[] = [];
    for (const value of Object.values(module)) {
      if (typeof value !== "function") continue;
      const helper = value as (...args: never[]) => unknown;
      try {
        outputs.push(String(helper("4000.00" as never, "0.500" as never)));
      } catch {
        // A helper that refuses these arguments has certainly not calculated
        // anything with them, which is the property under test.
      }
    }
    const rendered = outputs.join(" ");

    // 4000 × (1 − 0.5) = 2000. If any helper produced that, something in the
    // portal is doing the engine's arithmetic.
    expect(rendered).not.toContain("2000");
    expect(rendered).not.toContain("2,000");
  });

  it("exports no arithmetic helper by name", async () => {
    const module = await import("./studentView");
    for (const forbidden of [
      "calculateFee",
      "applyReduction",
      "computePayable",
      "discount",
      "total",
      "sum",
    ]) {
      expect(module).not.toHaveProperty(forbidden);
    }
  });
});

// --- rates ------------------------------------------------------------------

describe("ratePercent", () => {
  it("labels a rate the engine calculated", () => {
    expect(ratePercent("0.500")).toBe("50%");
    expect(ratePercent("0.000")).toBe("0%");
  });

  it("passes an unrecognised value through untouched", () => {
    expect(ratePercent("half")).toBe("half");
  });

  it("shows a dash for a missing rate", () => {
    expect(ratePercent(null)).toBe("—");
    expect(ratePercent("")).toBe("—");
  });
});

// --- months -----------------------------------------------------------------

describe("monthName", () => {
  it("names the month from the numbers the API sent", () => {
    expect(monthName(2026, 11)).toBe("November 2026");
    expect(monthName(2026, 1)).toBe("January 2026");
    expect(monthName(2026, 12)).toBe("December 2026");
  });

  it("does not build a Date, so no timezone can shift the month", () => {
    // A `new Date(2026, 0)` in a negative-offset zone can render as December of
    // the previous year. A lookup cannot.
    expect(monthName(2026, 1)).toContain("2026");
  });

  it("falls back rather than throwing on an impossible month", () => {
    expect(monthName(2026, 13)).toBe("2026-13");
    expect(monthName(2026, 0)).toBe("2026-00");
  });

  it("shows a dash when the period is missing", () => {
    expect(monthName(null, null)).toBe("—");
    expect(monthName(2026, null)).toBe("—");
  });
});

// --- rules ------------------------------------------------------------------

const BREAKDOWN = {
  rules: [
    { code: "PERSONAL_SHORT_HOLIDAY", fired: false, rate: "0.000", because: "no absence" },
    { code: "EXTENDED_ABSENCE", fired: true, rate: "0.500", because: "9 days missed" },
    { code: "COLLEGE_HOLIDAY", fired: false, rate: "0.000", because: "3 days" },
  ],
} as unknown as FeeBreakdown;

describe("ruleRows", () => {
  it("passes the engine's verdict through unchanged and in order", () => {
    const rows = ruleRows(BREAKDOWN);
    expect(rows).toEqual(BREAKDOWN.rules);
    expect(rows.map((r) => r.code)).toEqual([
      "PERSONAL_SHORT_HOLIDAY",
      "EXTENDED_ABSENCE",
      "COLLEGE_HOLIDAY",
    ]);
  });

  it("does not decide which rules fired", () => {
    const rows = ruleRows(BREAKDOWN);
    expect(rows.filter((r) => r.fired).map((r) => r.code)).toEqual(["EXTENDED_ABSENCE"]);
  });

  it("does not filter out rules that did not fire", () => {
    expect(ruleRows(BREAKDOWN)).toHaveLength(3);
  });

  it("returns nothing for a statement with no rules block", () => {
    expect(ruleRows(null)).toEqual([]);
    expect(ruleRows(undefined)).toEqual([]);
    expect(ruleRows({} as FeeBreakdown)).toEqual([]);
  });

  it("survives a rules value that is not an array", () => {
    expect(ruleRows({ rules: "nope" } as unknown as FeeBreakdown)).toEqual([]);
  });
});

// --- small formatters -------------------------------------------------------

describe("weekdayLine", () => {
  it("joins the days the API resolved", () => {
    expect(weekdayLine(["MON", "TUE", "WED"])).toBe("MON, TUE, WED");
  });

  it("shows a dash for an empty or missing schedule", () => {
    expect(weekdayLine([])).toBe("—");
    expect(weekdayLine(null)).toBe("—");
  });
});

describe("kilometres", () => {
  it("appends the unit without re-rounding", () => {
    expect(kilometres("2.10")).toBe("2.10 km");
    expect(kilometres("0.00")).toBe("0.00 km");
  });

  it("shows a dash for a missing distance", () => {
    expect(kilometres(null)).toBe("—");
    expect(kilometres("")).toBe("—");
  });
});
