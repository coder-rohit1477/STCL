// GENERATED FILE - do not edit. Source: packages/shared/domain.json
// contract version: 0.2.0

export type Role = "STUDENT" | "DRIVER" | "ADMIN" | "GUARDIAN";

export const roles: ReadonlyArray<{ value: Role; label: string }> = [
  { value: "STUDENT", label: "Student" },
  { value: "DRIVER", label: "Driver" },
  { value: "ADMIN", label: "Admin" },
  { value: "GUARDIAN", label: "Guardian" },
] as const;

export const rolesLabels: Readonly<Record<Role, string>> = {
  STUDENT: "Student",
  DRIVER: "Driver",
  ADMIN: "Admin",
  GUARDIAN: "Guardian",
};

export type RideState = "REQUESTED" | "ACCEPTED" | "DRIVER_ARRIVING" | "IN_PROGRESS" | "COMPLETED" | "CANCELLED";

export const rideStates: ReadonlyArray<{ value: RideState; label: string }> = [
  { value: "REQUESTED", label: "Requested" },
  { value: "ACCEPTED", label: "Accepted" },
  { value: "DRIVER_ARRIVING", label: "Driver arriving" },
  { value: "IN_PROGRESS", label: "In progress" },
  { value: "COMPLETED", label: "Completed" },
  { value: "CANCELLED", label: "Cancelled" },
] as const;

export const rideStatesLabels: Readonly<Record<RideState, string>> = {
  REQUESTED: "Requested",
  ACCEPTED: "Accepted",
  DRIVER_ARRIVING: "Driver arriving",
  IN_PROGRESS: "In progress",
  COMPLETED: "Completed",
  CANCELLED: "Cancelled",
};

export type RideType = "NOW" | "SCHEDULED" | "SUBSCRIPTION";

export const rideTypes: ReadonlyArray<{ value: RideType; label: string }> = [
  { value: "NOW", label: "Book now" },
  { value: "SCHEDULED", label: "Scheduled" },
  { value: "SUBSCRIPTION", label: "Monthly subscription" },
] as const;

export const rideTypesLabels: Readonly<Record<RideType, string>> = {
  NOW: "Book now",
  SCHEDULED: "Scheduled",
  SUBSCRIPTION: "Monthly subscription",
};

export type VerificationState = "PENDING" | "VERIFIED" | "REJECTED";

export const verificationStates: ReadonlyArray<{ value: VerificationState; label: string }> = [
  { value: "PENDING", label: "Pending review" },
  { value: "VERIFIED", label: "Verified" },
  { value: "REJECTED", label: "Rejected" },
] as const;

export const verificationStatesLabels: Readonly<Record<VerificationState, string>> = {
  PENDING: "Pending review",
  VERIFIED: "Verified",
  REJECTED: "Rejected",
};

export type PaymentState = "PENDING" | "PAID" | "FAILED" | "REFUNDED";

export const paymentStates: ReadonlyArray<{ value: PaymentState; label: string }> = [
  { value: "PENDING", label: "Pending" },
  { value: "PAID", label: "Paid" },
  { value: "FAILED", label: "Failed" },
  { value: "REFUNDED", label: "Refunded" },
] as const;

export const paymentStatesLabels: Readonly<Record<PaymentState, string>> = {
  PENDING: "Pending",
  PAID: "Paid",
  FAILED: "Failed",
  REFUNDED: "Refunded",
};

export type PaymentMethod = "UPI" | "CARD" | "WALLET" | "SUBSCRIPTION";

export const paymentMethods: ReadonlyArray<{ value: PaymentMethod; label: string }> = [
  { value: "UPI", label: "UPI" },
  { value: "CARD", label: "Card" },
  { value: "WALLET", label: "Wallet" },
  { value: "SUBSCRIPTION", label: "Covered by subscription" },
] as const;

export const paymentMethodsLabels: Readonly<Record<PaymentMethod, string>> = {
  UPI: "UPI",
  CARD: "Card",
  WALLET: "Wallet",
  SUBSCRIPTION: "Covered by subscription",
};

export type SubscriptionState = "PENDING" | "ACTIVE" | "EXPIRED" | "CANCELLED";

export const subscriptionStates: ReadonlyArray<{ value: SubscriptionState; label: string }> = [
  { value: "PENDING", label: "Awaiting payment" },
  { value: "ACTIVE", label: "Active" },
  { value: "EXPIRED", label: "Expired" },
  { value: "CANCELLED", label: "Cancelled" },
] as const;

export const subscriptionStatesLabels: Readonly<Record<SubscriptionState, string>> = {
  PENDING: "Awaiting payment",
  ACTIVE: "Active",
  EXPIRED: "Expired",
  CANCELLED: "Cancelled",
};

export type NotificationKind = "RIDE_UPDATE" | "PAYMENT" | "VERIFICATION" | "SOS" | "ANNOUNCEMENT";

export const notificationKinds: ReadonlyArray<{ value: NotificationKind; label: string }> = [
  { value: "RIDE_UPDATE", label: "Ride update" },
  { value: "PAYMENT", label: "Payment" },
  { value: "VERIFICATION", label: "Verification" },
  { value: "SOS", label: "Emergency" },
  { value: "ANNOUNCEMENT", label: "Announcement" },
] as const;

export const notificationKindsLabels: Readonly<Record<NotificationKind, string>> = {
  RIDE_UPDATE: "Ride update",
  PAYMENT: "Payment",
  VERIFICATION: "Verification",
  SOS: "Emergency",
  ANNOUNCEMENT: "Announcement",
};

export type SosState = "TRIGGERED" | "ACKNOWLEDGED" | "RESOLVED";

export const sosStates: ReadonlyArray<{ value: SosState; label: string }> = [
  { value: "TRIGGERED", label: "Triggered" },
  { value: "ACKNOWLEDGED", label: "Acknowledged" },
  { value: "RESOLVED", label: "Resolved" },
] as const;

export const sosStatesLabels: Readonly<Record<SosState, string>> = {
  TRIGGERED: "Triggered",
  ACKNOWLEDGED: "Acknowledged",
  RESOLVED: "Resolved",
};

export type ComplaintState = "OPEN" | "IN_REVIEW" | "RESOLVED" | "DISMISSED";

export const complaintStates: ReadonlyArray<{ value: ComplaintState; label: string }> = [
  { value: "OPEN", label: "Open" },
  { value: "IN_REVIEW", label: "In review" },
  { value: "RESOLVED", label: "Resolved" },
  { value: "DISMISSED", label: "Dismissed" },
] as const;

export const complaintStatesLabels: Readonly<Record<ComplaintState, string>> = {
  OPEN: "Open",
  IN_REVIEW: "In review",
  RESOLVED: "Resolved",
  DISMISSED: "Dismissed",
};

export type AlertChannel = "PUSH" | "SMS" | "CALL";

export const alertChannels: ReadonlyArray<{ value: AlertChannel; label: string }> = [
  { value: "PUSH", label: "Push notification" },
  { value: "SMS", label: "SMS" },
  { value: "CALL", label: "Phone call" },
] as const;

export const alertChannelsLabels: Readonly<Record<AlertChannel, string>> = {
  PUSH: "Push notification",
  SMS: "SMS",
  CALL: "Phone call",
};

export type Weekday = "MON" | "TUE" | "WED" | "THU" | "FRI" | "SAT" | "SUN";

export const weekdays: ReadonlyArray<{ value: Weekday; label: string }> = [
  { value: "MON", label: "Monday" },
  { value: "TUE", label: "Tuesday" },
  { value: "WED", label: "Wednesday" },
  { value: "THU", label: "Thursday" },
  { value: "FRI", label: "Friday" },
  { value: "SAT", label: "Saturday" },
  { value: "SUN", label: "Sunday" },
] as const;

export const weekdaysLabels: Readonly<Record<Weekday, string>> = {
  MON: "Monday",
  TUE: "Tuesday",
  WED: "Wednesday",
  THU: "Thursday",
  FRI: "Friday",
  SAT: "Saturday",
  SUN: "Sunday",
};

export type MapMode = "GOOGLE_STATIC" | "CANVAS";

export const mapModes: ReadonlyArray<{ value: MapMode; label: string }> = [
  { value: "GOOGLE_STATIC", label: "Google Maps" },
  { value: "CANVAS", label: "Preview map" },
] as const;

export const mapModesLabels: Readonly<Record<MapMode, string>> = {
  GOOGLE_STATIC: "Google Maps",
  CANVAS: "Preview map",
};

export const rideTransitions: Readonly<Record<RideState, ReadonlyArray<RideState>>> = {
  REQUESTED: ["ACCEPTED", "CANCELLED"],
  ACCEPTED: ["DRIVER_ARRIVING", "CANCELLED"],
  DRIVER_ARRIVING: ["IN_PROGRESS", "CANCELLED"],
  IN_PROGRESS: ["COMPLETED"],
  COMPLETED: [],
  CANCELLED: [],
};

export function canTransition(from: RideState, to: RideState): boolean {
  return rideTransitions[from].includes(to);
}

export const terminalRideStates: ReadonlyArray<RideState> = ["COMPLETED", "CANCELLED"];
