import '../../../core/domain/generated.dart';

/// Driver details, revealed to the student once a ride is ACCEPTED.
class DriverSummary {
  const DriverSummary({
    required this.fullName,
    required this.phone,
    required this.licenceNumber,
    this.averageRating,
  });

  factory DriverSummary.fromJson(Map<String, dynamic> json) => DriverSummary(
        fullName: json['full_name'] as String,
        phone: json['phone'] as String,
        licenceNumber: json['licence_number'] as String? ?? '',
        averageRating: json['average_rating'] as String?,
      );

  final String fullName;
  final String phone;
  final String licenceNumber;
  final String? averageRating;
}

/// Vehicle details, when the accepting driver has an active vehicle.
class VehicleSummary {
  const VehicleSummary({
    required this.registrationNumber,
    required this.make,
    required this.model,
    required this.colour,
  });

  factory VehicleSummary.fromJson(Map<String, dynamic> json) => VehicleSummary(
        registrationNumber: json['registration_number'] as String,
        make: json['make'] as String? ?? '',
        model: json['model'] as String? ?? '',
        colour: json['colour'] as String? ?? '',
      );

  final String registrationNumber;
  final String make;
  final String model;
  final String colour;

  String get describe {
    final parts = [colour, make, model].where((p) => p.isNotEmpty);
    return parts.isEmpty ? registrationNumber : parts.join(' ');
  }
}

/// The student a driver is picking up.
class StudentSummary {
  const StudentSummary({required this.fullName, required this.universityId});

  factory StudentSummary.fromJson(Map<String, dynamic> json) => StudentSummary(
        fullName: json['full_name'] as String,
        universityId: json['university_id'] as String? ?? '',
      );

  final String fullName;
  final String universityId;
}

/// A ride, as returned by the backend.
///
/// Both read shapes decode into this one class: the student payload carries
/// [driver]/[vehicle], the driver payload carries [student]. Absent blocks stay
/// null rather than being faked.
class Ride {
  const Ride({
    required this.id,
    required this.state,
    required this.stateLabel,
    required this.rideType,
    required this.rideTypeLabel,
    required this.pickupAddress,
    required this.pickupLatitude,
    required this.pickupLongitude,
    required this.dropoffAddress,
    required this.dropoffLatitude,
    required this.dropoffLongitude,
    required this.pickupAt,
    required this.createdAt,
    this.fareAmount,
    this.scheduledFor,
    this.driver,
    this.vehicle,
    this.student,
    this.acceptedAt,
    this.arrivingAt,
    this.arrivedAt,
    this.startedAt,
    this.completedAt,
    this.cancelledAt,
    this.cancellationReason = '',
    this.cancelledByRole,
    this.hasArrived = false,
    this.isTrackable = false,
    this.myRatingScore,
    this.allowedTransitions = const [],
  });

  factory Ride.fromJson(Map<String, dynamic> json) {
    final driverJson = json['driver'] as Map<String, dynamic>?;
    final vehicleJson = json['vehicle'] as Map<String, dynamic>?;
    final studentJson = json['student'] as Map<String, dynamic>?;

    return Ride(
      id: json['id'] as String,
      state: RideState.fromWire(json['state'] as String),
      stateLabel: json['state_label'] as String? ?? json['state'] as String,
      rideType: RideType.fromWire(json['ride_type'] as String),
      rideTypeLabel:
          json['ride_type_label'] as String? ?? json['ride_type'] as String,
      pickupAddress: json['pickup_address'] as String,
      pickupLatitude: json['pickup_latitude'] as String,
      pickupLongitude: json['pickup_longitude'] as String,
      dropoffAddress: json['dropoff_address'] as String,
      dropoffLatitude: json['dropoff_latitude'] as String,
      dropoffLongitude: json['dropoff_longitude'] as String,
      pickupAt: DateTime.parse(json['pickup_at'] as String).toLocal(),
      createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
      fareAmount: json['fare_amount'] as String?,
      scheduledFor: json['scheduled_for'] == null
          ? null
          : DateTime.parse(json['scheduled_for'] as String).toLocal(),
      driver: driverJson == null ? null : DriverSummary.fromJson(driverJson),
      vehicle:
          vehicleJson == null ? null : VehicleSummary.fromJson(vehicleJson),
      student:
          studentJson == null ? null : StudentSummary.fromJson(studentJson),
      acceptedAt: _time(json['accepted_at']),
      arrivingAt: _time(json['arriving_at']),
      arrivedAt: _time(json['arrived_at']),
      startedAt: _time(json['started_at']),
      completedAt: _time(json['completed_at']),
      cancelledAt: _time(json['cancelled_at']),
      cancellationReason: json['cancellation_reason'] as String? ?? '',
      cancelledByRole: json['cancelled_by_role'] == null
          ? null
          : Role.fromWire(json['cancelled_by_role'] as String),
      hasArrived: json['has_arrived'] as bool? ?? false,
      isTrackable: json['is_trackable'] as bool? ?? false,
      myRatingScore: json['my_rating_score'] as int?,
      allowedTransitions: (json['allowed_transitions'] as List<dynamic>? ?? [])
          .map((value) => RideState.fromWire(value as String))
          .toList(),
    );
  }

  static DateTime? _time(Object? value) =>
      value == null ? null : DateTime.parse(value as String).toLocal();

  final String id;
  final RideState state;
  final String stateLabel;
  final RideType rideType;
  final String rideTypeLabel;
  final String pickupAddress;

  /// Kept alongside the address so features needing a position — the SOS button
  /// in a phase with no device GPS — do not have to re-derive one.
  final String pickupLatitude;
  final String pickupLongitude;
  final String dropoffAddress;
  final String dropoffLatitude;
  final String dropoffLongitude;
  final DateTime pickupAt;
  final DateTime createdAt;
  final String? fareAmount;
  final DateTime? scheduledFor;
  final DriverSummary? driver;
  final VehicleSummary? vehicle;
  final StudentSummary? student;
  final DateTime? acceptedAt;
  final DateTime? arrivingAt;
  final DateTime? arrivedAt;
  final DateTime? startedAt;
  final DateTime? completedAt;
  final DateTime? cancelledAt;
  final String cancellationReason;
  final Role? cancelledByRole;

  /// Driver is waiting at the pickup point — a milestone inside DRIVER_ARRIVING,
  /// not a state of its own.
  final bool hasArrived;

  /// True while live driver location is meaningful (server's judgement).
  final bool isTrackable;

  /// The score the student gave this ride's driver, from the history list
  /// only; null when unrated or when the payload does not carry it.
  final int? myRatingScore;

  final List<RideState> allowedTransitions;

  bool get isScheduled => rideType == RideType.scheduled;

  bool get isTerminal => terminalRideStates.contains(state);

  /// True once a driver has been assigned.
  bool get hasDriver => driver != null;

  bool get isCancelled => state == RideState.cancelled;

  bool get isCompleted => state == RideState.completed;

  /// Whether the server says this transition is currently legal.
  bool allows(RideState target) => allowedTransitions.contains(target);

  /// Can the viewing side cancel? The server decides for real; this only keeps
  /// a doomed button off the screen.
  bool get isCancellable => allows(RideState.cancelled);
}
