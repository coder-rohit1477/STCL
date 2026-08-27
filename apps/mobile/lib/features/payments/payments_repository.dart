import '../../core/api/api_client.dart';
import 'models/payment.dart';
import 'models/subscription.dart';

/// Payment and subscription calls.
///
/// Note what no method here accepts: an amount. The server prices everything.
class PaymentsRepository {
  PaymentsRepository(this._client);

  final ApiClient _client;

  // ------------------------------------------------------- ride payments

  /// Open a checkout order for a ride. The amount comes from the ride's fare.
  Future<PaymentOrder> startRidePayment(String rideId) async =>
      PaymentOrder.fromJson(await _client.post('/rides/$rideId/pay/'));

  /// Settle a ride with an active monthly plan — no gateway involved.
  Future<Payment> settleWithPlan(String rideId) async =>
      Payment.fromJson(await _client.post('/rides/$rideId/pay/subscription/'));

  /// Verify a gateway result. Only a signature that verifies reaches PAID.
  Future<Payment> verify(
    String paymentId, {
    required String gatewayPaymentId,
    required String signature,
    String? method,
  }) async =>
      Payment.fromJson(
        await _client.post('/payments/$paymentId/verify/', {
          'razorpay_payment_id': gatewayPaymentId,
          'razorpay_signature': signature,
          if (method != null) 'method': method,
        }),
      );

  /// Record that a checkout was abandoned or declined.
  Future<Payment> fail(String paymentId, {String reason = ''}) async =>
      Payment.fromJson(
        await _client.post('/payments/$paymentId/fail/', {'reason': reason}),
      );

  /// Complete a **sandbox** payment without a real checkout.
  ///
  /// The backend asks its sandbox provider for a genuine signature and runs the
  /// same verification as any other payment. With a live gateway configured this
  /// returns 400 — there is no shortcut.
  Future<Payment> completeInSandbox(String paymentId) async => Payment.fromJson(
        await _client.post('/payments/$paymentId/demo-complete/'),
      );

  Future<List<Payment>> history() async {
    final rows = await _client.getList('/payments/');
    return rows.map(Payment.fromJson).toList();
  }

  Future<Payment> byId(String paymentId) async =>
      Payment.fromJson(await _client.get('/payments/$paymentId/'));

  // -------------------------------------------------------- subscriptions

  Future<SubscriptionQuote> quotePlan({
    required String pickupAddress,
    required String pickupLatitude,
    required String pickupLongitude,
    required String dropoffAddress,
    required String dropoffLatitude,
    required String dropoffLongitude,
    int? ridesIncluded,
  }) async =>
      SubscriptionQuote.fromJson(
        await _client.post('/subscriptions/quote/', {
          'pickup_address': pickupAddress,
          'pickup_latitude': pickupLatitude,
          'pickup_longitude': pickupLongitude,
          'dropoff_address': dropoffAddress,
          'dropoff_latitude': dropoffLatitude,
          'dropoff_longitude': dropoffLongitude,
          if (ridesIncluded != null) 'rides_included': ridesIncluded,
        }),
      );

  Future<SubscriptionCheckout> createPlan({
    required String pickupAddress,
    required String pickupLatitude,
    required String pickupLongitude,
    required String dropoffAddress,
    required String dropoffLatitude,
    required String dropoffLongitude,
    required List<String> weekdays,
    required String pickupTime,
  }) async =>
      SubscriptionCheckout.fromJson(
        await _client.post('/subscriptions/', {
          'pickup_address': pickupAddress,
          'pickup_latitude': pickupLatitude,
          'pickup_longitude': pickupLongitude,
          'dropoff_address': dropoffAddress,
          'dropoff_latitude': dropoffLatitude,
          'dropoff_longitude': dropoffLongitude,
          'weekdays': weekdays,
          'pickup_time': pickupTime,
        }),
      );

  Future<List<Subscription>> plans() async {
    final rows = await _client.getList('/subscriptions/');
    return rows.map(Subscription.fromJson).toList();
  }

  /// The current active plan, or null.
  Future<Subscription?> activePlan() async {
    try {
      return Subscription.fromJson(
        await _client.get('/subscriptions/active/'),
      );
    } on ApiException catch (error) {
      if (error.statusCode == 404) return null;
      rethrow;
    }
  }

  Future<Subscription> cancelPlan(String planId) async =>
      Subscription.fromJson(await _client.delete('/subscriptions/$planId/'));
}
