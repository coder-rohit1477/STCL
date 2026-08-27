import '../rides/ride_controllers.dart';
import 'models/payment.dart';
import 'models/subscription.dart';
import 'payments_repository.dart';

/// Where a checkout has got to, so the UI can show a real processing state.
enum CheckoutStage {
  idle,
  openingOrder,
  awaitingPayment,
  verifying,
  succeeded,
  failed,
}

/// Ride payments and payment history.
///
/// Every amount and every state here came from the backend. The controller does
/// not decide that a payment succeeded — it asks the server to verify, and
/// reports what the server said.
class PaymentsController extends LoadingController {
  PaymentsController(this._repository);

  final PaymentsRepository _repository;

  List<Payment> _history = const [];
  PaymentOrder? _order;
  Payment? _settled;
  CheckoutStage _stage = CheckoutStage.idle;

  List<Payment> get history => _history;
  PaymentOrder? get order => _order;

  /// The finished payment, once the server has confirmed it.
  Payment? get settled => _settled;

  CheckoutStage get stage => _stage;
  bool get isProcessing =>
      _stage == CheckoutStage.openingOrder || _stage == CheckoutStage.verifying;

  void _setStage(CheckoutStage stage) {
    _stage = stage;
    notifyListeners();
  }

  Future<bool> refreshHistory() => guard(() async {
        _history = await _repository.history();
      });

  /// Whether a ride already has a successful payment.
  Payment? paymentFor(String rideId) => _history
      .where((payment) => payment.rideId == rideId && payment.isPaid)
      .firstOrNull;

  void reset() {
    _order = null;
    _settled = null;
    _stage = CheckoutStage.idle;
    clearError();
  }

  /// Open a checkout order for a ride.
  Future<PaymentOrder?> openRideCheckout(String rideId) async {
    _settled = null;
    _setStage(CheckoutStage.openingOrder);

    PaymentOrder? opened;
    final ok = await guard(() async {
      opened = await _repository.startRidePayment(rideId);
    });
    if (!ok) {
      _setStage(CheckoutStage.failed);
      return null;
    }
    _order = opened;
    _setStage(CheckoutStage.awaitingPayment);
    return opened;
  }

  /// Complete the open order.
  ///
  /// In sandbox mode the backend produces a genuine signature and verifies it.
  /// With a live gateway this path is refused and a real checkout is required —
  /// so this method never fabricates a success.
  Future<Payment?> completeOpenOrder() async {
    final open = _order;
    if (open == null) return null;

    _setStage(CheckoutStage.verifying);
    Payment? paid;
    final ok = await guard(() async {
      paid = await _repository.completeInSandbox(open.payment.id);
      _history = await _repository.history();
    });
    if (!ok) {
      _setStage(CheckoutStage.failed);
      return null;
    }
    _settled = paid;
    _setStage(CheckoutStage.succeeded);
    return paid;
  }

  /// Record that the student backed out of the checkout.
  Future<bool> abandonOpenOrder(
      {String reason = 'Cancelled at checkout'}) async {
    final open = _order;
    if (open == null) return false;

    final ok = await guard(() async {
      await _repository.fail(open.payment.id, reason: reason);
      _history = await _repository.history();
    });
    _setStage(CheckoutStage.idle);
    _order = null;
    return ok;
  }

  /// Settle a ride with an active monthly plan.
  Future<Payment?> settleWithPlan(String rideId) async {
    _setStage(CheckoutStage.verifying);
    Payment? paid;
    final ok = await guard(() async {
      paid = await _repository.settleWithPlan(rideId);
      _history = await _repository.history();
    });
    if (!ok) {
      _setStage(CheckoutStage.failed);
      return null;
    }
    _settled = paid;
    _setStage(CheckoutStage.succeeded);
    return paid;
  }
}

/// Monthly commute plans.
class SubscriptionsController extends LoadingController {
  SubscriptionsController(this._repository);

  final PaymentsRepository _repository;

  List<Subscription> _plans = const [];
  Subscription? _active;
  SubscriptionQuote? _quote;
  SubscriptionCheckout? _checkout;

  List<Subscription> get plans => _plans;
  Subscription? get active => _active;
  SubscriptionQuote? get quote => _quote;
  SubscriptionCheckout? get checkout => _checkout;
  bool get hasActivePlan => _active != null;

  Future<bool> refresh() => guard(() async {
        final results = await Future.wait([
          _repository.plans(),
          _repository.activePlan(),
        ]);
        _plans = results[0] as List<Subscription>;
        _active = results[1] as Subscription?;
      });

  void clearQuote() {
    _quote = null;
    notifyListeners();
  }

  Future<SubscriptionQuote?> priceRoute({
    required String pickupAddress,
    required String pickupLatitude,
    required String pickupLongitude,
    required String dropoffAddress,
    required String dropoffLatitude,
    required String dropoffLongitude,
  }) async {
    SubscriptionQuote? priced;
    await guard(() async {
      priced = await _repository.quotePlan(
        pickupAddress: pickupAddress,
        pickupLatitude: pickupLatitude,
        pickupLongitude: pickupLongitude,
        dropoffAddress: dropoffAddress,
        dropoffLatitude: dropoffLatitude,
        dropoffLongitude: dropoffLongitude,
      );
    });
    _quote = priced;
    notifyListeners();
    return priced;
  }

  /// Start a plan. It is created PENDING; payment activates it.
  Future<SubscriptionCheckout?> startPlan({
    required String pickupAddress,
    required String pickupLatitude,
    required String pickupLongitude,
    required String dropoffAddress,
    required String dropoffLatitude,
    required String dropoffLongitude,
    required List<String> weekdays,
    required String pickupTime,
  }) async {
    SubscriptionCheckout? created;
    final ok = await guard(() async {
      created = await _repository.createPlan(
        pickupAddress: pickupAddress,
        pickupLatitude: pickupLatitude,
        pickupLongitude: pickupLongitude,
        dropoffAddress: dropoffAddress,
        dropoffLatitude: dropoffLatitude,
        dropoffLongitude: dropoffLongitude,
        weekdays: weekdays,
        pickupTime: pickupTime,
      );
    });
    if (!ok) return null;
    _checkout = created;
    notifyListeners();
    return created;
  }

  /// Pay for the plan just created. Activation happens server-side on verify.
  Future<Subscription?> payForCheckout() async {
    final pending = _checkout;
    if (pending == null) return null;

    Subscription? activated;
    final ok = await guard(() async {
      await _repository.completeInSandbox(pending.order.payment.id);
      // Re-read rather than assume: the server decides whether it is active.
      _plans = await _repository.plans();
      _active = await _repository.activePlan();
      activated = _plans
          .where((plan) => plan.id == pending.subscription.id)
          .firstOrNull;
    });
    if (!ok) return null;
    _checkout = null;
    notifyListeners();
    return activated;
  }

  Future<bool> cancel(String planId) => guard(() async {
        await _repository.cancelPlan(planId);
        _plans = await _repository.plans();
        _active = await _repository.activePlan();
      });
}

extension _FirstOrNull<T> on Iterable<T> {
  T? get firstOrNull => isEmpty ? null : first;
}
