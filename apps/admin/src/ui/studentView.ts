/** Presentation helpers for the student portal.
 *
 * Everything here turns values the backend already decided into something
 * readable. Nothing here decides anything.
 *
 * The line this module is careful about: **composing two backend numbers into a
 * label is presentation; doing arithmetic on them to produce a third number is
 * business logic**, and business logic lives on the server. So `occupancy`
 * renders "8 / 10" from two fields the API sent, and there is deliberately no
 * `availableSeats` helper — how many seats are free is an assignment decision
 * that belongs to the clustering phase, not to a screen.
 *
 * The same rule governs money. No function here multiplies, discounts, rounds
 * or re-derives an amount. `payable_amount` is shown because the backend stored
 * it, and if it is missing the screen says so rather than inventing a figure.
 */

import type { FeeBreakdown, FeeRule, StudentCab } from "../api/student";
import { rupees } from "./format";

/** What a screen shows where a financial value should be but is not.
 *
 * Deliberately not "₹0". A missing amount means the backend has not told us
 * what is owed; showing zero would state something false about a student's
 * bill. `format.rupeesShort()` returns "₹0" for a null and must therefore never
 * be used for a student financial value — `formatAmount` is what screens call.
 */
export const AMOUNT_UNAVAILABLE = "Amount unavailable";

/** Cab occupancy exactly as the backend reports it, e.g. "8 / 10".
 *
 * Both numbers come from the API. Nothing is subtracted.
 */
export function occupancy(cab: Pick<StudentCab, "occupied_seats" | "seat_capacity">): string {
  return `${cab.occupied_seats} / ${cab.seat_capacity}`;
}

/** A money value for display, or an honest statement that we do not have one.
 *
 * `rupees` formats the decimal string the API sent and never re-rounds it.
 */
export function formatAmount(amount: string | null | undefined): string {
  if (amount === null || amount === undefined || amount === "") return AMOUNT_UNAVAILABLE;
  return rupees(amount);
}

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
] as const;

/** "November 2026" from the year and month the API supplied.
 *
 * Built from a lookup rather than a `Date`, so no timezone can shift the month
 * a student is looking at — the same class of bug the backend engine avoids by
 * never reading a clock.
 */
export function monthName(
  year: number | null | undefined,
  month: number | null | undefined,
): string {
  if (year === null || year === undefined || month === null || month === undefined) return "—";
  const name = MONTHS[month - 1];
  return name ? `${name} ${year}` : `${year}-${String(month).padStart(2, "0")}`;
}

/** A percentage label for a rate the backend calculated, e.g. "0.500" -> "50%".
 *
 * This is formatting, not a decision: the rate is the engine's, and the label
 * only changes how it reads. The value is passed through untouched when it is
 * not a number we recognise.
 */
export function ratePercent(rate: string | null | undefined): string {
  if (rate === null || rate === undefined || rate === "") return "—";
  const value = Number(rate);
  if (Number.isNaN(value)) return rate;
  return `${value * 100}%`;
}

/** The rules the engine evaluated, in the order it evaluated them.
 *
 * A pass-through: `fired`, `rate` and `because` are the engine's verdict and
 * are never re-derived, re-ordered or filtered. A statement written before a
 * rule existed simply has fewer rows.
 */
export function ruleRows(breakdown: FeeBreakdown | null | undefined): FeeRule[] {
  if (!breakdown || !Array.isArray(breakdown.rules)) return [];
  return breakdown.rules;
}

/** Whether a statement carries enough to show a payable figure at all. */
export function hasAmount(amount: string | null | undefined): boolean {
  return amount !== null && amount !== undefined && amount !== "";
}

/** A weekday list as one line, e.g. "MON, TUE, WED". */
export function weekdayLine(days: string[] | null | undefined): string {
  if (!days || days.length === 0) return "—";
  return days.join(", ");
}

/** A distance the backend measured, e.g. "2.10" -> "2.10 km".
 *
 * The number is not recomputed or re-rounded — `core/geo.py` quantised it and
 * this only appends the unit.
 */
export function kilometres(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  return `${value} km`;
}
