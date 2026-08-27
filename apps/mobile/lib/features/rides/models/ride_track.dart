import '../../../core/domain/generated.dart';

/// One persisted driver location sample.
///
/// [isSimulated] distinguishes the demo feed from a real device, but both
/// travel the same path through the backend and arrive in the same shape.
class LocationPing {
  const LocationPing({
    required this.latitude,
    required this.longitude,
    required this.recordedAt,
    required this.isSimulated,
  });

  factory LocationPing.fromJson(Map<String, dynamic> json) => LocationPing(
        latitude: json['latitude'] as String,
        longitude: json['longitude'] as String,
        recordedAt: DateTime.parse(json['recorded_at'] as String).toLocal(),
        isSimulated: json['is_simulated'] as bool? ?? false,
      );

  final String latitude;
  final String longitude;
  final DateTime recordedAt;
  final bool isSimulated;

  /// "26.8431, 75.5651" — what the UI shows in place of a map this phase.
  String get coordinates => '$latitude, $longitude';
}

/// Which leg of the journey the driver is on.
enum TrackLeg {
  approach('APPROACH', 'On the way to pickup'),
  trip('TRIP', 'On the way to destination');

  const TrackLeg(this.wire, this.label);

  final String wire;
  final String label;

  static TrackLeg? fromWire(String? value) {
    if (value == null) return null;
    return TrackLeg.values.firstWhere(
      (leg) => leg.wire == value,
      orElse: () => throw ArgumentError('Unknown TrackLeg: $value'),
    );
  }
}

/// Live tracking snapshot for one ride, as served by `GET /rides/<id>/track/`.
///
/// Carries the ride state alongside the location so a single poll answers both
/// "where is my driver" and "what is happening" — the client never infers
/// progress from coordinates.
class RideTrack {
  const RideTrack({
    required this.rideId,
    required this.state,
    required this.stateLabel,
    required this.hasArrived,
    required this.isTrackable,
    required this.legProgress,
    required this.trail,
    required this.updatedAt,
    this.leg,
    this.latest,
    this.distanceRemainingKm,
  });

  factory RideTrack.fromJson(Map<String, dynamic> json) {
    final latestJson = json['latest'] as Map<String, dynamic>?;
    return RideTrack(
      rideId: json['ride_id'] as String,
      state: RideState.fromWire(json['state'] as String),
      stateLabel: json['state_label'] as String? ?? json['state'] as String,
      hasArrived: json['has_arrived'] as bool? ?? false,
      isTrackable: json['is_trackable'] as bool? ?? false,
      leg: TrackLeg.fromWire(json['leg'] as String?),
      legProgress: (json['leg_progress'] as num?)?.toDouble() ?? 0.0,
      latest: latestJson == null ? null : LocationPing.fromJson(latestJson),
      trail: (json['trail'] as List<dynamic>? ?? [])
          .map((row) => LocationPing.fromJson(row as Map<String, dynamic>))
          .toList(),
      distanceRemainingKm: json['distance_remaining_km'] as String?,
      updatedAt: DateTime.parse(json['updated_at'] as String).toLocal(),
    );
  }

  final String rideId;
  final RideState state;
  final String stateLabel;
  final bool hasArrived;
  final bool isTrackable;
  final TrackLeg? leg;

  /// 0.0–1.0 along the current leg.
  final double legProgress;

  final LocationPing? latest;

  /// Recent pings, oldest first, so a path can be drawn.
  final List<LocationPing> trail;

  final String? distanceRemainingKm;
  final DateTime updatedAt;

  bool get hasLocation => latest != null;

  /// True once the ride can no longer change — polling should stop.
  bool get isFinished => terminalRideStates.contains(state);
}
