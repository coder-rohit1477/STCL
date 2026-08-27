import '../../../core/domain/generated.dart';

/// A payment for a ride or a monthly plan.
///
/// The amount is always the server's. Nothing on this class can change it.
class Payment {
  const Payment({
    required this.id,
    required this.reference,
    required this.amount,
    required this.currency,
    required this.state,
    required this.stateLabel,
    required this.method,
    required this.methodLabel,
    required this.settles,
    required this.provider,
    required this.isSandbox,
    required this.createdAt,
    this.rideId,
    this.rideSummary,
    this.subscriptionId,
    this.orderId = '',
    this.gatewayPaymentId = '',
    this.paidAt,
    this.verifiedAt,
    this.refundedAt,
    this.failureReason = '',
  });

  factory Payment.fromJson(Map<String, dynamic> json) => Payment(
        id: json['id'] as String,
        reference: json['reference'] as String,
        amount: json['amount'] as String,
        currency: json['currency'] as String? ?? 'INR',
        state: PaymentState.fromWire(json['state'] as String),
        stateLabel: json['state_label'] as String? ?? json['state'] as String,
        method: PaymentMethod.fromWire(json['method'] as String),
        methodLabel:
            json['method_label'] as String? ?? json['method'] as String,
        settles: json['settles'] as String,
        provider: json['provider'] as String? ?? '',
        isSandbox: json['is_sandbox'] as bool? ?? true,
        createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
        rideId: json['ride_id'] as String?,
        rideSummary: json['ride_summary'] as String?,
        subscriptionId: json['subscription_id'] as String?,
        orderId: json['razorpay_order_id'] as String? ?? '',
        gatewayPaymentId: json['razorpay_payment_id'] as String? ?? '',
        paidAt: _time(json['paid_at']),
        verifiedAt: _time(json['verified_at']),
        refundedAt: _time(json['refunded_at']),
        failureReason: json['failure_reason'] as String? ?? '',
      );

  static DateTime? _time(Object? value) =>
      value == null ? null : DateTime.parse(value as String).toLocal();

  final String id;

  /// A short, quotable reference for a receipt.
  final String reference;

  final String amount;
  final String currency;
  final PaymentState state;
  final String stateLabel;
  final PaymentMethod method;
  final String methodLabel;

  /// "RIDE" or "SUBSCRIPTION".
  final String settles;

  final String provider;

  /// True for test-mode transactions. Always true in this prototype.
  final bool isSandbox;

  final DateTime createdAt;
  final String? rideId;
  final String? rideSummary;
  final String? subscriptionId;
  final String orderId;
  final String gatewayPaymentId;
  final DateTime? paidAt;
  final DateTime? verifiedAt;
  final DateTime? refundedAt;
  final String failureReason;

  bool get isPaid => state == PaymentState.paid;
  bool get isPending => state == PaymentState.pending;
  bool get isFailed => state == PaymentState.failed;
  bool get settlesRide => settles == 'RIDE';
  bool get coveredByPlan => method == PaymentMethod.subscription;
}

/// A checkout order: what a client needs to open a gateway sheet.
///
/// [publicKey] is publishable. The gateway secret never leaves the server, so
/// there is no field here that could carry it.
class PaymentOrder {
  const PaymentOrder({
    required this.payment,
    required this.orderId,
    required this.amountMinor,
    required this.currency,
    required this.publicKey,
    required this.provider,
    required this.isSandbox,
    required this.demoCompletionAvailable,
  });

  factory PaymentOrder.fromJson(Map<String, dynamic> json) => PaymentOrder(
        payment: Payment.fromJson(json['payment'] as Map<String, dynamic>),
        orderId: json['order_id'] as String,
        amountMinor: json['amount_minor'] as int,
        currency: json['currency'] as String? ?? 'INR',
        publicKey: json['public_key'] as String? ?? '',
        provider: json['provider'] as String? ?? '',
        isSandbox: json['is_sandbox'] as bool? ?? true,
        demoCompletionAvailable:
            json['demo_completion_available'] as bool? ?? false,
      );

  final Payment payment;
  final String orderId;
  final int amountMinor;
  final String currency;
  final String publicKey;
  final String provider;
  final bool isSandbox;

  /// True when the sandbox provider allows completing without a real checkout.
  final bool demoCompletionAvailable;
}
