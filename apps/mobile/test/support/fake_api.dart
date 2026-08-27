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

  /// Register a tracking response for a ride.
  ///
  /// [mapMode] mirrors what the backend decides: GOOGLE_STATIC when a Maps key
  /// is configured, CANVAS otherwise. Tests use it to check that the client
  /// renders whichever the server chose, and never mislabels the fallback.
  void stubTrack(
    String rideId, {
    String state = 'DRIVER_ARRIVING',
    String stateLabel = 'Driver arriving',
    String? leg = 'APPROACH',
    double legProgress = 0.375,
    bool hasArrived = false,
    bool isTrackable = true,
    List<Map<String, dynamic>> trail = const [],
    String? distanceRemainingKm = '1.25',
    int? etaMinutes = 4,
    String etaBasis = 'ESTIMATE_FIXED_SPEED',
    String mapMode = 'CANVAS',
    String? staticUrl,
  }) {
    on(
      'GET',
      '/rides/$rideId/track/',
      body: {
        'ride_id': rideId,
        'state': state,
        'state_label': stateLabel,
        'has_arrived': hasArrived,
        'is_trackable': isTrackable,
        'leg': leg,
        'leg_progress': legProgress,
        'latest': trail.isEmpty ? null : trail.last,
        'trail': trail,
        'distance_remaining_km': trail.isEmpty ? null : distanceRemainingKm,
        'eta_minutes': trail.isEmpty ? null : etaMinutes,
        'eta_basis': etaBasis,
        'route_distance_km': '19.09',
        'map': mapJson(
          mode: mapMode,
          staticUrl: staticUrl,
          driver: trail.isEmpty ? null : const {'x': 0.4, 'y': 0.55},
          trail: [
            for (var index = 0; index < trail.length; index++)
              {'x': 0.1 + index * 0.1, 'y': 0.2 + index * 0.08},
          ],
        ),
        'updated_at': '2026-08-27T12:00:00Z',
      },
    );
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
  bool hasArrived = false,
  bool isTrackable = false,
  String? cancelledByRole,
}) {
  const created = '2026-08-26T12:00:00Z';
  const stamp = '2026-08-26T12:05:00Z';

  /// Lifecycle timestamps are filled in for every step the ride has passed, so
  /// a fixture in a later state looks like a real one.
  bool reached(List<String> states) => states.contains(state);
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
    'has_arrived': hasArrived,
    'is_trackable': isTrackable,
    'accepted_at': reached([
      'ACCEPTED',
      'DRIVER_ARRIVING',
      'IN_PROGRESS',
      'COMPLETED',
      'CANCELLED',
    ])
        ? stamp
        : null,
    'arriving_at':
        reached(['DRIVER_ARRIVING', 'IN_PROGRESS', 'COMPLETED']) ? stamp : null,
    'arrived_at':
        hasArrived || reached(['IN_PROGRESS', 'COMPLETED']) ? stamp : null,
    'started_at': reached(['IN_PROGRESS', 'COMPLETED']) ? stamp : null,
    'completed_at': state == 'COMPLETED' ? stamp : null,
    'cancelled_at': state == 'CANCELLED' ? stamp : null,
    'cancellation_reason': '',
    'cancelled_by_role': cancelledByRole,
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

/// A location ping payload, shaped like the backend's serializer.
Map<String, dynamic> pingJson({
  String latitude = '26.840000',
  String longitude = '75.560000',
  String recordedAt = '2026-08-27T12:00:00Z',
  bool isSimulated = true,
}) =>
    {
      'latitude': latitude,
      'longitude': longitude,
      'recorded_at': recordedAt,
      'is_simulated': isSimulated,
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

/// The `map` block of a tracking payload.
///
/// Geometry is already normalised to 0..1 by the backend; the client only draws
/// it, so these are the same shapes a real response carries.
Map<String, dynamic> mapJson({
  String mode = 'CANVAS',
  String? staticUrl,
  Map<String, dynamic>? driver,
  List<Map<String, dynamic>> trail = const [],
}) =>
    {
      'mode': mode,
      'is_google': mode == 'GOOGLE_STATIC',
      'static_url': staticUrl,
      'canvas': {
        'pickup': const {'x': 0.1, 'y': 0.2},
        'dropoff': const {'x': 0.9, 'y': 0.85},
        'driver': driver,
        'trail': trail,
      },
    };

/// A payment payload, shaped like `PaymentSerializer`.
Map<String, dynamic> paymentJson({
  String id = 'cccccccc-0000-0000-0000-000000000001',
  String reference = 'STCL-PAY-000001',
  String amount = '259.08',
  String state = 'PENDING',
  String method = 'UPI',
  String settles = 'RIDE',
  String? rideId = 'aaaaaaaa-0000-0000-0000-000000000001',
  String? subscriptionId,
  String provider = 'SANDBOX',
  bool isSandbox = true,
  String orderId = 'order_sbx_0001',
  String? gatewayPaymentId,
  String? verifiedAt,
  String? paidAt,
  String failureReason = '',
}) {
  const stateLabels = {
    'PENDING': 'Pending',
    'PAID': 'Paid',
    'FAILED': 'Failed',
    'REFUNDED': 'Refunded',
  };
  const methodLabels = {
    'UPI': 'UPI',
    'CARD': 'Card',
    'NETBANKING': 'Net banking',
    'WALLET': 'Wallet',
    'SUBSCRIPTION': 'Monthly plan',
  };
  return {
    'id': id,
    'reference': reference,
    'amount': amount,
    'currency': 'INR',
    'state': state,
    'state_label': stateLabels[state] ?? state,
    'method': method,
    'method_label': methodLabels[method] ?? method,
    'settles': settles,
    'ride_id': rideId,
    'ride_summary': rideId == null ? null : 'MUJ — Main Gate → Vaishali Nagar',
    'subscription_id': subscriptionId,
    'provider': provider,
    'is_sandbox': isSandbox,
    'razorpay_order_id': orderId,
    'razorpay_payment_id': gatewayPaymentId,
    'verified_at': verifiedAt,
    'paid_at': paidAt,
    'refunded_at': null,
    'failure_reason': failureReason,
    'created_at': '2026-08-27T12:00:00Z',
  };
}

/// A checkout order, shaped like `PaymentOrderSerializer`.
///
/// Note there is no secret here: `public_key` is the publishable key, which is
/// the only gateway credential a client ever receives.
Map<String, dynamic> orderJson({
  Map<String, dynamic>? payment,
  String orderId = 'order_sbx_0001',
  int amountMinor = 25908,
  bool demoCompletionAvailable = true,
}) =>
    {
      'payment': payment ?? paymentJson(),
      'order_id': orderId,
      'amount_minor': amountMinor,
      'currency': 'INR',
      'public_key': 'rzp_test_sandbox',
      'provider': 'SANDBOX',
      'is_sandbox': true,
      'demo_completion_available': demoCompletionAvailable,
    };

/// A monthly plan, shaped like `SubscriptionSerializer`.
Map<String, dynamic> subscriptionJson({
  String id = 'dddddddd-0000-0000-0000-000000000001',
  String state = 'PENDING',
  List<String> weekdays = const ['MON', 'TUE', 'WED', 'THU', 'FRI'],
  String pickupTime = '08:30:00',
  String amount = '9583.20',
  int ridesIncluded = 40,
  int ridesUsed = 0,
  String? activatedAt,
  String? cancelledAt,
}) {
  const stateLabels = {
    'PENDING': 'Awaiting payment',
    'ACTIVE': 'Active',
    'EXPIRED': 'Expired',
    'CANCELLED': 'Cancelled',
  };
  const transitions = {
    'PENDING': ['ACTIVE', 'CANCELLED'],
    'ACTIVE': ['EXPIRED', 'CANCELLED'],
    'EXPIRED': <String>[],
    'CANCELLED': <String>[],
  };
  return {
    'id': id,
    'state': state,
    'state_label': stateLabels[state] ?? state,
    'is_active': state == 'ACTIVE',
    'allowed_transitions': transitions[state] ?? const <String>[],
    'pickup_address': 'MUJ — Main Gate',
    'dropoff_address': 'Vaishali Nagar',
    'weekdays': weekdays,
    'pickup_time': pickupTime,
    'schedule_summary': '${weekdays.join(', ')} at 08:30',
    'period_start': '2026-08-27',
    'period_end': '2026-09-26',
    'amount': amount,
    'rides_included': ridesIncluded,
    'rides_used': ridesUsed,
    'rides_remaining': ridesIncluded - ridesUsed,
    'has_remaining_rides': ridesUsed < ridesIncluded,
    'activated_at': activatedAt,
    'cancelled_at': cancelledAt,
    'created_at': '2026-08-27T12:00:00Z',
    'updated_at': '2026-08-27T12:00:00Z',
  };
}

/// A monthly price preview, shaped like `SubscriptionQuoteSerializer`.
const planQuoteJson = {
  'per_ride_fare': '259.08',
  'rides_included': 40,
  'undiscounted': '10363.20',
  'monthly_amount': '7772.40',
  'discount_percent': 25,
  'currency': 'INR',
  'pricing_model': 'FIXED',
};
