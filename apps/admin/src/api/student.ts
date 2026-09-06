/** Student-portal API calls, one function per backend endpoint.
 *
 * The types mirror the serializers in `backend/api/commute/serializers.py` and
 * `accounts/serializers.py`. Enum-shaped fields reuse the generated contract
 * types rather than re-declaring string unions, so a contract change breaks the
 * build instead of silently mismatching at runtime.
 *
 * None of these paths carries an identifier, and none takes a query parameter.
 * That is the backend's design: every endpoint is a view of the authenticated
 * caller, so there is nothing here for a URL to get wrong.
 *
 * **These interfaces are a compile-time guardrail, not a filter.** `apiGet`
 * casts an untyped JSON body; leaving `licence_number` off an interface stops
 * this codebase referencing it, but it would not strip the field from a
 * response. The runtime guarantee is the backend's allow-list serializers. What
 * the types buy is that a developer cannot reach for a forbidden field without
 * `tsc` refusing to build.
 *
 * Amounts arrive as decimal **strings** and stay strings all the way to the
 * screen. Nothing in the portal parses one into a number to do arithmetic with:
 * the fee was calculated and persisted by the backend, and the portal's only
 * job is to show what it stored.
 */

import { apiGet } from "./client";
import type { PaymentMethod, PaymentState, VerificationState } from "../domain/generated";

// --- Profile ----------------------------------------------------------------

export interface StudentProfile {
  id: string;
  university_id: string;
  full_name: string;
  phone: string;
  email: string;
  college_name: string;
  home_address: string;
  verification_state: VerificationState;
  verification_state_label: string;
  commute_weekdays: string[];
  commute_weekdays_source: "STUDENT" | "INSTITUTION_DEFAULT";
  created_at: string;
}

// --- Commute ----------------------------------------------------------------

export interface StudentCluster {
  name: string;
  diameter_km: string;
}

/** Occupancy as the backend reports it. The portal never computes free seats:
 *  how full a cab is, is an assignment decision and belongs to Phase D. */
export interface StudentCab {
  label: string;
  occupied_seats: number;
  seat_capacity: number;
}

export interface StudentDriver {
  full_name: string;
  phone: string;
  average_rating: string | null;
}

export interface StudentVehicle {
  registration_number: string;
  make: string;
  model: string;
  colour: string;
}

export interface StudentAssignment {
  pickup_sequence: number;
  distance_from_centre_km: string;
  leg_distance_km: string;
  cluster: StudentCluster;
  cab: StudentCab;
  driver: StudentDriver;
  vehicle: StudentVehicle;
}

/** `assignment` is null when the student has no cab yet — a state, not an error. */
export interface StudentCommute {
  assignment: StudentAssignment | null;
}

// --- Fees -------------------------------------------------------------------
//
// Every field below is copied from the persisted statement. A block missing
// from an older statement renders as nulls rather than raising, which is why so
// much of this shape is nullable — an absent value is shown as absent, never
// replaced by a number the backend did not send.

export interface FeePeriod {
  year: number | null;
  month: number | null;
  days_in_month: number | null;
  first_day: string | null;
  last_day: string | null;
}

export interface FeeSchedule {
  commute_weekdays: string[] | null;
  source: string | null;
  scheduled_commute_days: number | null;
}

export interface FeeHolidayRange {
  name: string | null;
  start: string | null;
  end: string | null;
}

export interface FeeCollegeHolidays {
  calendar_days: number | null;
  threshold_days: number | null;
  ranges: FeeHolidayRange[];
}

export interface FeeAbsenceRange {
  start: string | null;
  end: string | null;
}

export interface FeeAbsences {
  missed_commute_days: number | null;
  longest_run_commute_days: number | null;
  threshold_commute_days: number | null;
  runs: number[] | null;
  ranges: FeeAbsenceRange[];
}

/** One rule the engine evaluated. `fired` and `rate` are the engine's verdict
 *  and are rendered verbatim — the portal never decides whether a rule applied. */
export interface FeeRule {
  code: string | null;
  fired: boolean | null;
  rate: string | null;
  because: string | null;
}

export interface FeeComposition {
  method: string | null;
  applied_rate: string | null;
  applied_reason: string | null;
}

export interface FeeAmounts {
  base_fee: string | null;
  base_fee_source: string | null;
  payable_amount: string | null;
}

export interface FeeBreakdown {
  period: FeePeriod;
  schedule: FeeSchedule;
  college_holidays: FeeCollegeHolidays;
  absences: FeeAbsences;
  rules: FeeRule[];
  composition: FeeComposition;
  amounts: FeeAmounts;
}

export interface FeePayment {
  id: string;
  amount: string;
  currency: string;
  method: PaymentMethod;
  method_label: string;
  state: PaymentState;
  state_label: string;
  reference: string;
  is_sandbox: boolean;
  failure_reason: string;
  created_at: string;
  paid_at: string | null;
  refunded_at: string | null;
}

export interface FeeStatement {
  id: string;
  period_year: number;
  period_month: number;
  period_label: string;
  base_fee: string;
  reduction_rate: string;
  reduction_reason: string;
  reduction_reason_label: string;
  payable_amount: string;
  is_reduced: boolean;
  is_paid: boolean;
  computed_at: string | null;
  breakdown: FeeBreakdown;
  payments: FeePayment[];
}

/** `statement` is null when this month has not been billed yet. `period` names
 *  the month either way, so the screen is never ambiguous about what it shows. */
export interface CurrentFee {
  period: { year: number; month: number };
  statement: FeeStatement | null;
}

// --- Calls ------------------------------------------------------------------

export const fetchStudentProfile = () => apiGet<StudentProfile>("/student/profile/");

export const fetchStudentCommute = () => apiGet<StudentCommute>("/student/commute/");

export const fetchStudentFees = () => apiGet<FeeStatement[]>("/student/fees/");

export const fetchCurrentFee = () => apiGet<CurrentFee>("/student/fees/current/");
