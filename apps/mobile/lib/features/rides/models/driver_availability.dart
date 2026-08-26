/// A driver's ONLINE/OFFLINE state plus whether they are allowed to work.
///
/// [isVerified] matters for the UI: an unverified driver cannot go online at
/// all, and the dashboard explains why rather than silently failing.
class DriverAvailability {
  const DriverAvailability({
    required this.isOnline,
    required this.isVerified,
    required this.verificationState,
    required this.canAcceptRides,
  });

  factory DriverAvailability.fromJson(Map<String, dynamic> json) =>
      DriverAvailability(
        isOnline: json['is_online'] as bool,
        isVerified: json['is_verified'] as bool,
        verificationState: json['verification_state'] as String,
        canAcceptRides: json['can_accept_rides'] as bool,
      );

  final bool isOnline;
  final bool isVerified;
  final String verificationState;
  final bool canAcceptRides;

  String get label => isOnline ? 'Online' : 'Offline';
}
