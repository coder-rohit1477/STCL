/** Emergency (SOS) calls for the admin panel. */

import { apiRequest } from "./client";
import type { RideState, SosState } from "../domain/generated";

export interface SosEvent {
  id: string;
  state: SosState;
  state_label: string;
  is_open: boolean;
  triggered_at: string;
  latitude: string;
  longitude: string;
  note: string;
  raised_by_name: string;
  raised_by_phone: string;
  student_name: string | null;
  university_id: string | null;
  ride_id: string | null;
  ride_state: RideState | null;
  dropoff_address: string | null;
  acknowledged_by_name: string | null;
  acknowledged_at: string | null;
  resolved_at: string | null;
  alert_count: number;
}

/** Every alert still needing attention, newest first. */
export const fetchOpenAlerts = () => apiRequest<SosEvent[]>("/admin/sos/");

/** Every alert ever raised. An admin's `/sos/` scope is the whole platform. */
export const fetchAllAlerts = () => apiRequest<SosEvent[]>("/sos/");

/** TRIGGERED → ACKNOWLEDGED. Admin takes ownership. */
export const acknowledgeAlert = (id: string) =>
  apiRequest<SosEvent>(`/sos/${id}/acknowledge/`, { method: "POST" });

/** Close an alert. */
export const resolveAlert = (id: string, note = "") =>
  apiRequest<SosEvent>(`/sos/${id}/resolve/`, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
