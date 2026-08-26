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
    required this.dropoffAddress,
    required this.pickupAt,
    required this.createdAt,
    this.fareAmount,
    this.scheduledFor,
    this.driver,
    this.vehicle,
    this.student,
    this.acceptedAt,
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
      dropoffAddress: json['dropoff_address'] as String,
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
      acceptedAt: json['accepted_at'] == null
          ? null
          : DateTime.parse(json['accepted_at'] as String).toLocal(),
      allowedTransitions: (json['allowed_transitions'] as List<dynamic>? ?? [])
          .map((value) => RideState.fromWire(value as String))
          .toList(),
    );
  }

  final String id;
  final RideState state;
  final String stateLabel;
  final RideType rideType;
  final String rideTypeLabel;
  final String pickupAddress;
  final String dropoffAddress;
  final DateTime pickupAt;
  final DateTime createdAt;
  final String? fareAmount;
  final DateTime? scheduledFor;
  final DriverSummary? driver;
  final VehicleSummary? vehicle;
  final StudentSummary? student;
  final DateTime? acceptedAt;
  final List<RideState> allowedTransitions;

  bool get isScheduled => rideType == RideType.scheduled;

  bool get isTerminal => terminalRideStates.contains(state);

  /// True once a driver has been assigned.
  bool get hasDriver => driver != null;
}
