/** Display formatting.
 *
 * The amount tests matter most: the API sends money as decimal *strings*, and
 * these helpers must not silently re-round one.
 */

import { describe, expect, it } from "vitest";
import {
  dash,
  kilometres,
  minutes,
  ratingWithCount,
  relative,
  rupees,
  rupeesShort,
} from "./format";

describe("rupees", () => {
  it("formats a decimal string exactly", () => {
    expect(rupees("259.08")).toBe("₹259.08");
  });

  it("groups thousands the Indian way", () => {
    expect(rupees("845000.00")).toBe("₹8,45,000.00");
  });

  it("keeps both paise digits", () => {
    expect(rupees("100")).toBe("₹100.00");
  });

  it("shows a dash rather than a zero for a missing amount", () => {
    // A ride with no fare yet is not a free ride.
    expect(rupees(null)).toBe("—");
    expect(rupees(undefined)).toBe("—");
    expect(rupees("")).toBe("—");
  });

  it("passes an unparseable value through rather than inventing a number", () => {
    expect(rupees("not-money")).toBe("₹not-money");
  });
});

describe("rupeesShort", () => {
  it("drops the paise for a dashboard tile", () => {
    expect(rupeesShort("8450.49")).toBe("₹8,450");
  });

  it("reads zero as zero, not as absent", () => {
    expect(rupeesShort("0.00")).toBe("₹0");
    expect(rupeesShort(null)).toBe("₹0");
  });
});

describe("relative", () => {
  it("says just now for the last minute", () => {
    expect(relative(new Date().toISOString())).toBe("just now");
  });

  it("counts minutes", () => {
    const fiveMinutesAgo = new Date(Date.now() - 5 * 60_000).toISOString();
    expect(relative(fiveMinutesAgo)).toBe("5 min ago");
  });

  it("counts hours", () => {
    const threeHoursAgo = new Date(Date.now() - 3 * 3_600_000).toISOString();
    expect(relative(threeHoursAgo)).toBe("3 h ago");
  });

  it("counts days", () => {
    const twoDaysAgo = new Date(Date.now() - 2 * 86_400_000).toISOString();
    expect(relative(twoDaysAgo)).toBe("2 d ago");
  });

  it("dashes a missing timestamp", () => {
    expect(relative(null)).toBe("—");
  });
});

describe("kilometres and minutes", () => {
  it("shows one decimal place", () => {
    expect(kilometres("11.94")).toBe("11.9 km");
  });

  it("dashes an absent distance rather than showing 0 km", () => {
    expect(kilometres(null)).toBe("—");
  });

  it("dashes an absent ETA rather than fabricating one", () => {
    expect(minutes(null)).toBe("—");
    expect(minutes(18)).toBe("18 min");
  });

  it("keeps a genuine zero ETA", () => {
    expect(minutes(0)).toBe("0 min");
  });
});

describe("dash", () => {
  it("replaces nothing with an em dash", () => {
    expect(dash(null)).toBe("—");
    expect(dash("")).toBe("—");
    expect(dash("RJ14-CA-2026")).toBe("RJ14-CA-2026");
  });
});

describe("ratingWithCount", () => {
  it("shows the average and how many ratings it rests on", () => {
    expect(ratingWithCount("4.50", 2)).toBe("4.50 (2)");
  });

  it("is a dash before the first rating", () => {
    expect(ratingWithCount(null, 0)).toBe("—");
  });
});
