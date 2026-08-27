// GENERATED FILE - do not edit. Source: packages/shared/domain.json
// contract version: 0.2.0

enum Role {
  student('STUDENT', 'Student'),
  driver('DRIVER', 'Driver'),
  admin('ADMIN', 'Admin'),
  guardian('GUARDIAN', 'Guardian');

  const Role(this.wire, this.label);
  final String wire;
  final String label;

  static Role fromWire(String value) =>
      Role.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown Role: $value'));
}

enum RideState {
  requested('REQUESTED', 'Requested'),
  accepted('ACCEPTED', 'Accepted'),
  driverArriving('DRIVER_ARRIVING', 'Driver arriving'),
  inProgress('IN_PROGRESS', 'In progress'),
  completed('COMPLETED', 'Completed'),
  cancelled('CANCELLED', 'Cancelled');

  const RideState(this.wire, this.label);
  final String wire;
  final String label;

  static RideState fromWire(String value) =>
      RideState.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown RideState: $value'));
}

enum RideType {
  now('NOW', 'Book now'),
  scheduled('SCHEDULED', 'Scheduled'),
  subscription('SUBSCRIPTION', 'Monthly subscription');

  const RideType(this.wire, this.label);
  final String wire;
  final String label;

  static RideType fromWire(String value) =>
      RideType.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown RideType: $value'));
}

enum VerificationState {
  pending('PENDING', 'Pending review'),
  verified('VERIFIED', 'Verified'),
  rejected('REJECTED', 'Rejected');

  const VerificationState(this.wire, this.label);
  final String wire;
  final String label;

  static VerificationState fromWire(String value) =>
      VerificationState.values.firstWhere((e) => e.wire == value,
          orElse: () =>
              throw ArgumentError('Unknown VerificationState: $value'));
}

enum PaymentState {
  pending('PENDING', 'Pending'),
  paid('PAID', 'Paid'),
  failed('FAILED', 'Failed'),
  refunded('REFUNDED', 'Refunded');

  const PaymentState(this.wire, this.label);
  final String wire;
  final String label;

  static PaymentState fromWire(String value) =>
      PaymentState.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown PaymentState: $value'));
}

enum PaymentMethod {
  upi('UPI', 'UPI'),
  card('CARD', 'Card'),
  wallet('WALLET', 'Wallet'),
  subscription('SUBSCRIPTION', 'Covered by subscription');

  const PaymentMethod(this.wire, this.label);
  final String wire;
  final String label;

  static PaymentMethod fromWire(String value) =>
      PaymentMethod.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown PaymentMethod: $value'));
}

enum SubscriptionState {
  pending('PENDING', 'Awaiting payment'),
  active('ACTIVE', 'Active'),
  expired('EXPIRED', 'Expired'),
  cancelled('CANCELLED', 'Cancelled');

  const SubscriptionState(this.wire, this.label);
  final String wire;
  final String label;

  static SubscriptionState fromWire(String value) =>
      SubscriptionState.values.firstWhere((e) => e.wire == value,
          orElse: () =>
              throw ArgumentError('Unknown SubscriptionState: $value'));
}

enum NotificationKind {
  rideUpdate('RIDE_UPDATE', 'Ride update'),
  payment('PAYMENT', 'Payment'),
  verification('VERIFICATION', 'Verification'),
  sos('SOS', 'Emergency'),
  announcement('ANNOUNCEMENT', 'Announcement');

  const NotificationKind(this.wire, this.label);
  final String wire;
  final String label;

  static NotificationKind fromWire(String value) =>
      NotificationKind.values.firstWhere((e) => e.wire == value,
          orElse: () =>
              throw ArgumentError('Unknown NotificationKind: $value'));
}

enum SosState {
  triggered('TRIGGERED', 'Triggered'),
  acknowledged('ACKNOWLEDGED', 'Acknowledged'),
  resolved('RESOLVED', 'Resolved');

  const SosState(this.wire, this.label);
  final String wire;
  final String label;

  static SosState fromWire(String value) =>
      SosState.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown SosState: $value'));
}

enum ComplaintState {
  open('OPEN', 'Open'),
  inReview('IN_REVIEW', 'In review'),
  resolved('RESOLVED', 'Resolved'),
  dismissed('DISMISSED', 'Dismissed');

  const ComplaintState(this.wire, this.label);
  final String wire;
  final String label;

  static ComplaintState fromWire(String value) =>
      ComplaintState.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown ComplaintState: $value'));
}

enum AlertChannel {
  push('PUSH', 'Push notification'),
  sms('SMS', 'SMS'),
  call('CALL', 'Phone call');

  const AlertChannel(this.wire, this.label);
  final String wire;
  final String label;

  static AlertChannel fromWire(String value) =>
      AlertChannel.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown AlertChannel: $value'));
}

enum Weekday {
  mon('MON', 'Monday'),
  tue('TUE', 'Tuesday'),
  wed('WED', 'Wednesday'),
  thu('THU', 'Thursday'),
  fri('FRI', 'Friday'),
  sat('SAT', 'Saturday'),
  sun('SUN', 'Sunday');

  const Weekday(this.wire, this.label);
  final String wire;
  final String label;

  static Weekday fromWire(String value) =>
      Weekday.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown Weekday: $value'));
}

enum MapMode {
  googleStatic('GOOGLE_STATIC', 'Google Maps'),
  canvas('CANVAS', 'Preview map');

  const MapMode(this.wire, this.label);
  final String wire;
  final String label;

  static MapMode fromWire(String value) =>
      MapMode.values.firstWhere((e) => e.wire == value,
          orElse: () => throw ArgumentError('Unknown MapMode: $value'));
}

const Map<RideState, List<RideState>> rideTransitions = {
  RideState.requested: [RideState.accepted, RideState.cancelled],
  RideState.accepted: [RideState.driverArriving, RideState.cancelled],
  RideState.driverArriving: [RideState.inProgress, RideState.cancelled],
  RideState.inProgress: [RideState.completed],
  RideState.completed: [],
  RideState.cancelled: [],
};

bool canTransition(RideState from, RideState to) =>
    rideTransitions[from]?.contains(to) ?? false;

const List<RideState> terminalRideStates = [
  RideState.completed,
  RideState.cancelled
];
