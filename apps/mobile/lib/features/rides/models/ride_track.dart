import '../../../core/domain/generated.dart';

/// Drawable route geometry, normalised to 0..1 by the backend.
///
/// The client paints these; it never computes a position itself.
class MapPoint {
  const MapPoint({required this.x, required this.y});

  factory MapPoint.fromJson(Map<String, dynamic> json) => MapPoint(
        x: (json['x'] as num).toDouble(),
        y: (json['y'] as num).toDouble(),
      );

  final double x;
  final double y;

  @override
  bool operator ==(Object other) =>
      other is MapPoint && other.x == x && other.y == y;

  @override
  int get hashCode => Object.hash(x, y);
}

/// How the route should be drawn, and the geometry for it.
///
/// [mode] is the backend's decision, based on whether a Google Maps key is
/// configured. The client must not claim Google when [isGoogle] is false.
class RideMap {
  const RideMap({
    required this.mode,
    required this.isGoogle,
    required this.canvas,
    this.staticUrl,
  });

  factory RideMap.fromJson(Map<String, dynamic> json) => RideMap(
        mode: MapMode.fromWire(json['mode'] as String),
        isGoogle: json['is_google'] as bool? ?? false,
        staticUrl: json['static_url'] as String?,
        canvas: CanvasRoute.fromJson(json['canvas'] as Map<String, dynamic>),
      );

  final MapMode mode;

  /// True only when the backend produced a real Google Static Maps URL.
  final bool isGoogle;

  final String? staticUrl;
  final CanvasRoute canvas;

  bool get canRenderGoogle => isGoogle && (staticUrl?.isNotEmpty ?? false);
}

/// The fallback route, as normalised points.
class CanvasRoute {
  const CanvasRoute({
    required this.pickup,
    required this.dropoff,
    this.driver,
    this.trail = const [],
  });

  factory CanvasRoute.fromJson(Map<String, dynamic> json) => CanvasRoute(
        pickup: MapPoint.fromJson(json['pickup'] as Map<String, dynamic>),
        dropoff: MapPoint.fromJson(json['dropoff'] as Map<String, dynamic>),
        driver: json['driver'] == null
            ? null
            : MapPoint.fromJson(json['driver'] as Map<String, dynamic>),
        trail: (json['trail'] as List<dynamic>? ?? [])
            .map((row) => MapPoint.fromJson(row as Map<String, dynamic>))
            .toList(),
      );

  final MapPoint pickup;
  final MapPoint dropoff;
  final MapPoint? driver;
  final List<MapPoint> trail;
}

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

  /// "26.8431, 75.5651" — shown beside the map as the exact position.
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
    required this.map,
    required this.etaBasis,
    required this.routeDistanceKm,
    this.leg,
    this.latest,
    this.distanceRemainingKm,
    this.etaMinutes,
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
      etaMinutes: json['eta_minutes'] as int?,
      etaBasis: json['eta_basis'] as String? ?? 'ESTIMATE_FIXED_SPEED',
      routeDistanceKm: json['route_distance_km'] as String? ?? '0.00',
      map: RideMap.fromJson(json['map'] as Map<String, dynamic>),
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

  /// Minutes to arrival, or null when there is nothing to estimate.
  final int? etaMinutes;

  /// How the ETA was derived. Never traffic-aware in this phase.
  final String etaBasis;

  final String routeDistanceKm;
  final RideMap map;
  final DateTime updatedAt;

  bool get hasLocation => latest != null;

  /// True once the ride can no longer change — polling should stop.
  bool get isFinished => terminalRideStates.contains(state);

  /// "8 min" — or null when no estimate is available.
  String? get etaLabel => etaMinutes == null ? null : '$etaMinutes min';

  /// Whether the ETA came from anything traffic-aware. It did not.
  bool get etaIsEstimate => etaBasis.startsWith('ESTIMATE');
}
