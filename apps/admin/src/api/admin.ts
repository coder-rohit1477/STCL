/** Admin-panel API calls, one function per backend endpoint.
 *
 * The types here mirror the serializers in `backend/api/console/serializers.py`
 * and `accounts/serializers.py`. Enum-shaped fields reuse the generated contract
 * types rather than re-declaring string unions, so a contract change breaks the
 * build instead of silently mismatching at runtime.
 */

import { apiGet, apiPost, type SessionUser } from "./client";
import type {
  ComplaintState,
  PaymentMethod,
  PaymentState,
  RideState,
  RideType,
  Role,
  VerificationState,
} from "../domain/generated";

// --- Sign-in ----------------------------------------------------------------

export interface AdminSession {
  access: string;
  refresh: string;
  user: SessionUser;
}

/** Phone + password. The backend refuses a non-admin before issuing anything.
 *
 * The phone number is trimmed here rather than in the form: a number pasted
 * from a chat message carries whitespace, and every caller would otherwise have
 * to remember to strip it. */
export const adminLogin = (phone: string, password: string) =>
  apiPost<AdminSession>("/admin/login/", { phone: phone.trim(), password });

// --- Dashboard --------------------------------------------------------------

export interface Dashboard {
  students: { total: number; verified: number; pending: number; rejected: number };
  drivers: {
    total: number;
    verified: number;
    pending: number;
    rejected: number;
    online: number;
    awaiting_review: number;
  };
  rides: {
    total: number;
    requested: number;
    active: number;
    completed: number;
    cancelled: number;
    by_state: Record<RideState, number>;
  };
  revenue: {
    currency: string;
    /** A decimal string, not a number — see RevenueSerializer. */
    collected: string;
    refunded: string;
    from_rides: string;
    from_subscriptions: string;
    payments_paid: number;
    payments_pending: number;
    payments_failed: number;
    active_subscriptions: number;
    is_sandbox: boolean;
  };
  sos: {
    total: number;
    open: number;
    triggered: number;
    acknowledged: number;
    resolved: number;
  };
  complaints: Record<ComplaintState, number>;
  generated_at: string;
}

export const fetchDashboard = () => apiGet<Dashboard>("/admin/dashboard/");

// --- Drivers and verification ----------------------------------------------

export interface ReviewableDocument {
  kind: "LICENCE" | "IDENTITY" | "VEHICLE_RC";
  label: string;
  reference: string;
  has_reference: boolean;
  has_file: boolean;
  file_url: string | null;
}

export interface DriverVehicle {
  registration_number: string;
  make: string;
  model: string;
  colour: string;
  seat_capacity: number;
  verification_state: VerificationState;
}

export interface Driver {
  id: string;
  full_name: string;
  phone: string;
  licence_number: string;
  identity_number: string;
  verification_state: VerificationState;
  verification_state_label: string;
  is_verified: boolean;
  is_online: boolean;
  can_accept_rides: boolean;
  has_submitted_documents: boolean;
  allowed_verification_transitions: VerificationState[];
  documents: ReviewableDocument[];
  vehicle: DriverVehicle | null;
  rejection_reason: string;
  documents_submitted_at: string | null;
  verified_at: string | null;
  verified_by_name: string | null;
  average_rating: string | null;
  created_at: string;
}

export const fetchVerificationQueue = () =>
  apiGet<Driver[]>("/admin/drivers/?awaiting_review=true");

export const fetchDrivers = (verification?: VerificationState) =>
  apiGet<Driver[]>(
    verification ? `/admin/drivers/?verification=${verification}` : "/admin/drivers/",
  );

export const approveDriver = (id: string) => apiPost<Driver>(`/admin/drivers/${id}/approve/`);

export const rejectDriver = (id: string, reason: string) =>
  apiPost<Driver>(`/admin/drivers/${id}/reject/`, { reason });

// --- Students ---------------------------------------------------------------

export interface Student {
  id: string;
  full_name: string;
  phone: string;
  email: string;
  university_id: string;
  college_name: string;
  home_address: string;
  verification_state: VerificationState;
  verification_state_label: string;
  is_phone_verified: boolean;
  is_active: boolean;
  ride_count: number;
  guardian_count: number;
  /** How drivers rate this student, averaged; null until the first rating. */
  average_rating: string | null;
  ratings_count: number;
  created_at: string;
}

export const fetchStudents = (search = "") =>
  apiGet<Student[]>(
    search ? `/admin/students/?search=${encodeURIComponent(search)}` : "/admin/students/",
  );

// --- Rides ------------------------------------------------------------------

export interface Ride {
  id: string;
  reference: string;
  state: RideState;
  state_label: string;
  is_active: boolean;
  ride_type: RideType;
  ride_type_label: string;
  student_name: string;
  student_phone: string;
  university_id: string;
  driver_name: string | null;
  driver_phone: string | null;
  vehicle_registration: string | null;
  pickup_address: string;
  dropoff_address: string;
  fare_amount: string | null;
  pickup_at: string;
  scheduled_for: string | null;
  accepted_at: string | null;
  arrived_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  cancellation_reason: string;
  cancelled_by_role: Role | null;
  created_at: string;
}

/** Normalised 0..1 point in the fallback map's own canvas space. */
export interface CanvasPoint {
  x: number;
  y: number;
}

export interface RideMap {
  mode: "GOOGLE_STATIC" | "CANVAS";
  is_google: boolean;
  static_url: string | null;
  canvas: {
    pickup: CanvasPoint;
    dropoff: CanvasPoint;
    driver: CanvasPoint | null;
    trail: CanvasPoint[];
  };
  pickup: { latitude: string; longitude: string };
  dropoff: { latitude: string; longitude: string };
}

export interface RideDetail extends Ride {
  licence_number: string | null;
  vehicle: Omit<DriverVehicle, "seat_capacity"> | null;
  pickup_latitude: string;
  pickup_longitude: string;
  dropoff_latitude: string;
  dropoff_longitude: string;
  distance_km: string;
  distance_remaining_km: string | null;
  eta_minutes: number | null;
  /** Always ESTIMATE_FIXED_SPEED — the ETA is not traffic-aware. */
  eta_basis: string;
  is_trackable: boolean;
  has_arrived: boolean;
  allowed_transitions: RideState[];
  latest_location: {
    latitude: string;
    longitude: string;
    recorded_at: string;
    is_simulated: boolean;
  } | null;
  map: RideMap;
}

/** `ACTIVE` is not a ride state — it is the three in-flight states at once. */
export type RideFilter = RideState | "ACTIVE" | "ALL";

export const fetchRides = (filter: RideFilter = "ACTIVE", search = "") => {
  const query = new URLSearchParams();
  if (filter !== "ALL") query.set("state", filter);
  if (search) query.set("search", search);
  const suffix = query.toString();
  return apiGet<Ride[]>(suffix ? `/admin/rides/?${suffix}` : "/admin/rides/");
};

export const fetchRide = (id: string) => apiGet<RideDetail>(`/admin/rides/${id}/`);

// --- Complaints -------------------------------------------------------------

export interface Complaint {
  id: string;
  reference: string;
  subject: string;
  description: string;
  state: ComplaintState;
  state_label: string;
  is_open: boolean;
  allowed_transitions: ComplaintState[];
  raised_by_name: string;
  raised_by_phone: string;
  raised_by_role: Role;
  ride_id: string | null;
  ride_summary: string | null;
  ride_state: RideState | null;
  admin_response: string;
  handled_by_name: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export type ComplaintFilter = ComplaintState | "OPEN_ONLY" | "ALL";

export const fetchComplaints = (filter: ComplaintFilter = "OPEN_ONLY") =>
  apiGet<Complaint[]>(
    filter === "ALL" ? "/admin/complaints/" : `/admin/complaints/?state=${filter}`,
  );

export const setComplaintState = (id: string, state: ComplaintState, response = "") =>
  apiPost<Complaint>(`/admin/complaints/${id}/state/`, { state, response });

// --- Payments (read-only) ---------------------------------------------------

export interface Payment {
  id: string;
  reference: string;
  student_name: string;
  amount: string;
  currency: string;
  state: PaymentState;
  state_label: string;
  method: PaymentMethod;
  method_label: string;
  settles: "RIDE" | "SUBSCRIPTION";
  ride_summary: string | null;
  provider: string;
  is_sandbox: boolean;
  verified_at: string | null;
  paid_at: string | null;
  refunded_at: string | null;
  failure_reason: string;
  created_at: string;
}

export const fetchPayments = (state?: PaymentState) =>
  apiGet<Payment[]>(state ? `/admin/payments/?state=${state}` : "/admin/payments/");

/** A monthly-fee payment, from its own read-only ledger. */
export interface FeePaymentRow {
  id: string;
  reference: string;
  student_name: string;
  university_id: string;
  period_label: string;
  amount: string;
  currency: string;
  state: PaymentState;
  state_label: string;
  method: PaymentMethod;
  method_label: string;
  provider: string;
  is_sandbox: boolean;
  paid_at: string | null;
  refunded_at: string | null;
  failure_reason: string;
  created_at: string;
}

export const fetchFeePayments = (state?: PaymentState) =>
  apiGet<FeePaymentRow[]>(state ? `/admin/fee-payments/?state=${state}` : "/admin/fee-payments/");
