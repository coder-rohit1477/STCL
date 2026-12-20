import '../../../core/domain/generated.dart';
import 'payment.dart';

/// A monthly commute plan.
///
/// Starts PENDING; only a verified payment makes it ACTIVE.
class Subscription {
  const Subscription({
    required this.id,
    required this.state,
    required this.stateLabel,
    required this.isActive,
    required this.pickupAddress,
    required this.dropoffAddress,
    required this.weekdays,
    required this.scheduleSummary,
    required this.periodStart,
    required this.periodEnd,
    required this.amount,
    required this.ridesIncluded,
    required this.ridesUsed,
    this.pickupTime,
    this.ridesRemaining,
    this.activatedAt,
    this.cancelledAt,
  });

  factory Subscription.fromJson(Map<String, dynamic> json) => Subscription(
        id: json['id'] as String,
        state: SubscriptionState.fromWire(json['state'] as String),
        stateLabel: json['state_label'] as String? ?? json['state'] as String,
        isActive: json['is_active'] as bool? ?? false,
        pickupAddress: json['pickup_address'] as String? ?? '',
        dropoffAddress: json['dropoff_address'] as String? ?? '',
        weekdays: (json['weekdays'] as List<dynamic>? ?? [])
            .map((day) => day as String)
            .toList(),
        scheduleSummary: json['schedule_summary'] as String? ?? '',
        periodStart: DateTime.parse(json['period_start'] as String),
        periodEnd: DateTime.parse(json['period_end'] as String),
        amount: json['amount'] as String,
        ridesIncluded: json['rides_included'] as int? ?? 0,
        ridesUsed: json['rides_used'] as int? ?? 0,
        pickupTime: json['pickup_time'] as String?,
        ridesRemaining: json['rides_remaining'] as int?,
        activatedAt: json['activated_at'] == null
            ? null
            : DateTime.parse(json['activated_at'] as String).toLocal(),
        cancelledAt: json['cancelled_at'] == null
            ? null
            : DateTime.parse(json['cancelled_at'] as String).toLocal(),
      );

  final String id;
  final SubscriptionState state;
  final String stateLabel;
  final bool isActive;
  final String pickupAddress;
  final String dropoffAddress;
  final List<String> weekdays;
  final String scheduleSummary;
  final DateTime periodStart;
  final DateTime periodEnd;
  final String amount;
  final int ridesIncluded;
  final int ridesUsed;
  final String? pickupTime;

  /// Null means unlimited within the period.
  final int? ridesRemaining;

  final DateTime? activatedAt;
  final DateTime? cancelledAt;

  bool get isPending => state == SubscriptionState.pending;
  bool get isCancellable =>
      state == SubscriptionState.pending || state == SubscriptionState.active;
  String get route => '$pickupAddress to $dropoffAddress';
}

/// A monthly price preview. Fixed pricing: no demand or time component.
class SubscriptionQuote {
  const SubscriptionQuote({
    required this.perRideFare,
    required this.ridesIncluded,
    required this.undiscounted,
    required this.monthlyAmount,
    required this.discountPercent,
    required this.currency,
    required this.pricingModel,
  });

  factory SubscriptionQuote.fromJson(Map<String, dynamic> json) =>
      SubscriptionQuote(
        perRideFare: json['per_ride_fare'] as String,
        ridesIncluded: json['rides_included'] as int,
        undiscounted: json['undiscounted'] as String,
        monthlyAmount: json['monthly_amount'] as String,
        discountPercent: json['discount_percent'] as int,
        currency: json['currency'] as String? ?? 'INR',
        pricingModel: json['pricing_model'] as String? ?? 'FIXED',
      );

  final String perRideFare;
  final int ridesIncluded;
  final String undiscounted;
  final String monthlyAmount;
  final int discountPercent;
  final String currency;
  final String pricingModel;
}

/// A new plan plus the order that will activate it.
class SubscriptionCheckout {
  const SubscriptionCheckout({required this.subscription, required this.order});

  factory SubscriptionCheckout.fromJson(Map<String, dynamic> json) =>
      SubscriptionCheckout(
        subscription: Subscription.fromJson(
          json['subscription'] as Map<String, dynamic>,
        ),
        order: PaymentOrder.fromJson(json['order'] as Map<String, dynamic>),
      );

  final Subscription subscription;
  final PaymentOrder order;
}
