import '../../core/api/api_client.dart';
import '../../core/domain/generated.dart';
import 'models/driver_availability.dart';
import 'models/fare_quote.dart';
import 'models/place.dart';
import 'models/ride.dart';
import 'models/ride_track.dart';

/// Every ride-related backend call, in one place.
///
/// Keeping the paths here means the screens never build URLs, and swapping the
/// transport later touches one file.
class RidesRepository {
  RidesRepository(this._client);

  final ApiClient _client;

  static Map<String, dynamic> _trip({
    required Place pickup,
    required Place destination,
  }) =>
      {
        'pickup_address': pickup.label,
        'pickup_latitude': pickup.latitude,
        'pickup_longitude': pickup.longitude,
        'dropoff_address': destination.label,
        'dropoff_latitude': destination.latitude,
        'dropoff_longitude': destination.longitude,
      };

  // ------------------------------------------------------------- student

  /// Preview the fixed fare before booking (the SRS 'View Fare' requirement).
  Future<FareQuote> quote({
    required Place pickup,
    required Place destination,
  }) async {
    final json = await _client.post(
      '/rides/quote/',
      _trip(pickup: pickup, destination: destination),
    );
    return FareQuote.fromJson(json);
  }

  /// Book a ride. [scheduledFor] is required for a SCHEDULED booking.
  Future<Ride> createRide({
    required Place pickup,
    required Place destination,
    required RideType rideType,
    DateTime? scheduledFor,
  }) async {
    final json = await _client.post('/rides/', {
      'ride_type': rideType.wire,
      if (scheduledFor != null)
        'scheduled_for': scheduledFor.toUtc().toIso8601String(),
      ..._trip(pickup: pickup, destination: destination),
    });
    return Ride.fromJson(json);
  }

  /// The calling student's rides, newest first.
  Future<List<Ride>> myRides() async {
    final rows = await _client.getList('/rides/');
    return rows.map(Ride.fromJson).toList();
  }

  /// The student's current in-flight ride, or null if there is none.
  Future<Ride?> myActiveRide() async {
    try {
      final json = await _client.get('/rides/active/');
      return Ride.fromJson(json);
    } on ApiException catch (error) {
      if (error.statusCode == 404) return null;
      rethrow;
    }
  }

  Future<Ride> rideById(String id) async {
    final json = await _client.get('/rides/$id/');
    return Ride.fromJson(json);
  }

  // -------------------------------------------------------------- driver

  Future<DriverAvailability> availability() async {
    final json = await _client.get('/driver/availability/');
    return DriverAvailability.fromJson(json);
  }

  Future<DriverAvailability> setAvailability({required bool online}) async {
    final json = await _client.post('/driver/availability/', {
      'availability': online ? 'ONLINE' : 'OFFLINE',
    });
    return DriverAvailability.fromJson(json);
  }

  /// Open ride requests this driver may accept.
  Future<List<Ride>> availableRequests() async {
    final rows = await _client.getList('/driver/requests/');
    return rows.map(Ride.fromJson).toList();
  }

  /// Rides assigned to this driver that are still in flight.
  Future<List<Ride>> myActiveRides() async {
    final rows = await _client.getList('/driver/rides/active/');
    return rows.map(Ride.fromJson).toList();
  }

  /// This driver's finished trips, newest first, each carrying the score
  /// the driver gave the student (`my_rating_score`).
  Future<List<Ride>> myTripHistory() async {
    final rows = await _client.getList('/driver/rides/history/');
    return rows.map(Ride.fromJson).toList();
  }

  /// Accept an open request: REQUESTED -> ACCEPTED.
  Future<Ride> acceptRide(String id) async {
    final json = await _client.post('/driver/requests/$id/accept/');
    return Ride.fromJson(json);
  }

  // ----------------------------------------------------- ride lifecycle

  /// ACCEPTED -> DRIVER_ARRIVING. The driver has set off.
  Future<Ride> markArriving(String id) async =>
      Ride.fromJson(await _client.post('/driver/rides/$id/arriving/'));

  /// Stamp arrival at the pickup point. State stays DRIVER_ARRIVING.
  Future<Ride> markArrived(String id) async =>
      Ride.fromJson(await _client.post('/driver/rides/$id/arrived/'));

  /// DRIVER_ARRIVING -> IN_PROGRESS. The student is on board.
  Future<Ride> startTrip(String id) async =>
      Ride.fromJson(await _client.post('/driver/rides/$id/start/'));

  /// IN_PROGRESS -> COMPLETED. The destination has been reached.
  Future<Ride> completeTrip(String id) async =>
      Ride.fromJson(await _client.post('/driver/rides/$id/complete/'));

  /// Cancel as either the student or the assigned driver — the backend applies
  /// the rules for whichever role is calling.
  Future<Ride> cancelRide(String id, {String reason = ''}) async =>
      Ride.fromJson(
        await _client.post('/rides/$id/cancel/', {'reason': reason}),
      );

  // ---------------------------------------------------------- tracking

  /// Report this device's real position for an assigned ride.
  Future<LocationPing> reportLocation(
    String id, {
    required String latitude,
    required String longitude,
  }) async =>
      LocationPing.fromJson(
        await _client.post('/driver/rides/$id/location/', {
          'latitude': latitude,
          'longitude': longitude,
        }),
      );

  /// Advance the controlled simulated feed one step, server-side.
  ///
  /// The next point is computed and persisted by the backend, so nothing about
  /// the driver's progress is invented on the device.
  Future<LocationPing> simulateLocation(String id) async =>
      LocationPing.fromJson(
        await _client.post('/driver/rides/$id/location/simulate/'),
      );

  /// Current state plus the driver's latest persisted location.
  Future<RideTrack> track(String id) async =>
      RideTrack.fromJson(await _client.get('/rides/$id/track/'));
}
