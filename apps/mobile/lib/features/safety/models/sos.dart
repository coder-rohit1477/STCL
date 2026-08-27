import '../../../core/domain/generated.dart';

/// One recipient's delivery record for an alert.
///
/// [delivered] is honest: no channel is integrated in this phase, so the
/// backend writes every row undelivered with a reason.
class SosAlert {
  const SosAlert({
    required this.recipientName,
    required this.recipientKind,
    required this.channel,
    required this.delivered,
    this.failureReason = '',
  });

  factory SosAlert.fromJson(Map<String, dynamic> json) => SosAlert(
        recipientName: json['recipient_name'] as String,
        recipientKind: json['recipient_kind'] as String,
        channel: json['channel'] as String,
        delivered: json['delivered'] as bool? ?? false,
        failureReason: json['failure_reason'] as String? ?? '',
      );

  final String recipientName;
  final String recipientKind;
  final String channel;
  final bool delivered;
  final String failureReason;

  String get describeKind => switch (recipientKind) {
        'EMERGENCY_CONTACT' => 'Emergency contact',
        'GUARDIAN' => 'Guardian',
        'ADMIN' => 'Admin',
        'STUDENT' => 'Student',
        'DRIVER' => 'Driver',
        _ => recipientKind,
      };
}

/// An emergency alert.
///
/// An SOS has its own lifecycle and never moves the ride it is attached to —
/// [rideState] is carried for context only.
class SosEvent {
  const SosEvent({
    required this.id,
    required this.state,
    required this.stateLabel,
    required this.isOpen,
    required this.triggeredAt,
    required this.latitude,
    required this.longitude,
    required this.alertCount,
    this.note = '',
    this.raisedByName,
    this.studentName,
    this.universityId,
    this.rideId,
    this.rideState,
    this.dropoffAddress,
    this.acknowledgedByName,
    this.acknowledgedAt,
    this.resolvedAt,
    this.alerts = const [],
  });

  factory SosEvent.fromJson(Map<String, dynamic> json) => SosEvent(
        id: json['id'] as String,
        state: SosState.fromWire(json['state'] as String),
        stateLabel: json['state_label'] as String? ?? json['state'] as String,
        isOpen: json['is_open'] as bool? ?? false,
        triggeredAt: DateTime.parse(json['triggered_at'] as String).toLocal(),
        latitude: json['latitude'] as String,
        longitude: json['longitude'] as String,
        alertCount: json['alert_count'] as int? ?? 0,
        note: json['note'] as String? ?? '',
        raisedByName: json['raised_by_name'] as String?,
        studentName: json['student_name'] as String?,
        universityId: json['university_id'] as String?,
        rideId: json['ride_id'] as String?,
        rideState: json['ride_state'] == null
            ? null
            : RideState.fromWire(json['ride_state'] as String),
        dropoffAddress: json['dropoff_address'] as String?,
        acknowledgedByName: json['acknowledged_by_name'] as String?,
        acknowledgedAt: json['acknowledged_at'] == null
            ? null
            : DateTime.parse(json['acknowledged_at'] as String).toLocal(),
        resolvedAt: json['resolved_at'] == null
            ? null
            : DateTime.parse(json['resolved_at'] as String).toLocal(),
        alerts: (json['alerts'] as List<dynamic>? ?? [])
            .map((row) => SosAlert.fromJson(row as Map<String, dynamic>))
            .toList(),
      );

  final String id;
  final SosState state;
  final String stateLabel;
  final bool isOpen;
  final DateTime triggeredAt;
  final String latitude;
  final String longitude;
  final int alertCount;
  final String note;
  final String? raisedByName;
  final String? studentName;
  final String? universityId;
  final String? rideId;

  /// The ride's state when read — context, never changed by the SOS.
  final RideState? rideState;
  final String? dropoffAddress;
  final String? acknowledgedByName;
  final DateTime? acknowledgedAt;
  final DateTime? resolvedAt;
  final List<SosAlert> alerts;

  String get coordinates => '$latitude, $longitude';
  bool get isDuringRide => rideId != null;
}
