import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:stcl_mobile/core/api/api_client.dart';

/// A scripted `http.Client` so widget tests exercise the real [ApiClient],
/// repository and controllers without a running backend.
///
/// Register handlers by "METHOD /path"; anything unregistered fails loudly
/// rather than silently returning an empty body.
class FakeHttpClient extends http.BaseClient {
  FakeHttpClient();

  final Map<String, _Handler> _handlers = {};
  final List<String> calls = [];
  final List<Map<String, dynamic>> bodies = [];

  void on(
    String method,
    String path, {
    required Object body,
    int status = 200,
  }) {
    _handlers['${method.toUpperCase()} $path'] =
        _Handler(status: status, body: body);
  }

  /// Convenience: register the full set a driver dashboard needs.
  void stubDriver({
    bool online = true,
    bool verified = true,
    List<Map<String, dynamic>> requests = const [],
    List<Map<String, dynamic>> activeRides = const [],
  }) {
    on('GET', '/driver/availability/', body: {
      'availability': online ? 'ONLINE' : 'OFFLINE',
      'is_online': online,
      'is_verified': verified,
      'verification_state': verified ? 'VERIFIED' : 'PENDING',
      'can_accept_rides': verified && online,
    });
    on('GET', '/driver/requests/', body: requests);
    on('GET', '/driver/rides/active/', body: activeRides);
  }

  /// Convenience: register the full set a student dashboard needs.
  void stubStudent({
    Map<String, dynamic>? activeRide,
    List<Map<String, dynamic>> history = const [],
  }) {
    if (activeRide == null) {
      on('GET', '/rides/active/',
          body: {'detail': 'No active ride.'}, status: 404);
    } else {
      on('GET', '/rides/active/', body: activeRide);
    }
    on('GET', '/rides/', body: history);
  }

  bool wasCalled(String method, String path) =>
      calls.contains('${method.toUpperCase()} $path');

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final path = request.url.path.replaceFirst('/api/v1', '');
    final key = '${request.method} $path';
    calls.add(key);

    if (request is http.Request && request.body.isNotEmpty) {
      final decoded = jsonDecode(request.body);
      if (decoded is Map<String, dynamic>) bodies.add(decoded);
    }

    final handler = _handlers[key];
    if (handler == null) {
      return _respond(
        404,
        {'detail': 'FakeHttpClient has no handler for $key'},
      );
    }
    return _respond(handler.status, handler.body);
  }

  http.StreamedResponse _respond(int status, Object body) {
    final encoded = utf8.encode(jsonEncode(body));
    return http.StreamedResponse(
      Stream.value(encoded),
      status,
      headers: {'content-type': 'application/json'},
    );
  }
}

class _Handler {
  const _Handler({required this.status, required this.body});

  final int status;
  final Object body;
}

/// Build an [ApiClient] backed by [fake] with a stable base URL.
ApiClient fakeApiClient(FakeHttpClient fake) =>
    ApiClient(httpClient: fake, baseUrl: '/api/v1');

/// A ride payload shaped like the backend's student serializer.
Map<String, dynamic> rideJson({
  String id = 'aaaaaaaa-0000-0000-0000-000000000001',
  String state = 'REQUESTED',
  String stateLabel = 'Requested',
  String rideType = 'NOW',
  String rideTypeLabel = 'Book now',
  String fare = '259.08',
  String pickup = 'MUJ — Main Gate',
  String dropoff = 'Vaishali Nagar',
  Map<String, dynamic>? driver,
  Map<String, dynamic>? vehicle,
  Map<String, dynamic>? student,
  String? scheduledFor,
  List<String> allowedTransitions = const ['ACCEPTED', 'CANCELLED'],
}) {
  const created = '2026-08-26T12:00:00Z';
  return {
    'id': id,
    'state': state,
    'state_label': stateLabel,
    'ride_type': rideType,
    'ride_type_label': rideTypeLabel,
    'pickup_address': pickup,
    'pickup_latitude': '26.843100',
    'pickup_longitude': '75.565100',
    'dropoff_address': dropoff,
    'dropoff_latitude': '26.909700',
    'dropoff_longitude': '75.742500',
    'scheduled_for': scheduledFor,
    'pickup_at': scheduledFor ?? created,
    'fare_amount': fare,
    'driver': driver,
    'vehicle': vehicle,
    'student': student,
    'allowed_transitions': allowedTransitions,
    'accepted_at': state == 'ACCEPTED' ? '2026-08-26T12:05:00Z' : null,
    'cancelled_at': null,
    'cancellation_reason': '',
    'created_at': created,
    'updated_at': created,
  };
}

const driverJson = {
  'full_name': 'David Kumar',
  'phone': '+919000000202',
  'licence_number': 'RJ14-2026-0101',
  'average_rating': null,
};

const vehicleJson = {
  'registration_number': 'RJ14-CA-2026',
  'make': 'Maruti Suzuki',
  'model': 'Dzire',
  'colour': 'White',
};

const studentJson = {
  'full_name': 'Sarah Sharma',
  'university_id': 'MUJ2427010101',
};

const quoteJson = {
  'distance_km': '19.09',
  'fare_amount': '259.08',
  'currency': 'INR',
  'breakdown': {
    'base_fare': '30.00',
    'per_km_rate': '12.00',
    'distance_km': '19.09',
    'distance_component': '229.08',
    'minimum_fare': '50.00',
    'total': '259.08',
    'pricing_model': 'FIXED',
  },
};
