import '../../core/api/api_client.dart';
import '../../core/domain/generated.dart';
import 'models/driver_availability.dart';
import 'models/fare_quote.dart';
import 'models/place.dart';
import 'models/ride.dart';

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

  /// Accept an open request: REQUESTED -> ACCEPTED.
  Future<Ride> acceptRide(String id) async {
    final json = await _client.post('/driver/requests/$id/accept/');
    return Ride.fromJson(json);
  }
}
