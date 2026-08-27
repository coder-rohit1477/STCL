import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/domain/generated.dart';
import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/trip_route.dart';
import '../rides/models/ride.dart';
import 'models/payment.dart';
import 'models/subscription.dart';
import 'payments_controller.dart';

/// Paying for one ride.
///
/// One screen, four states: fare summary, processing, success, failure. The
/// amount shown is the server's — this screen has no way to change it.
class PaymentScreen extends StatefulWidget {
  const PaymentScreen({required this.ride, super.key});

  final Ride ride;

  @override
  State<PaymentScreen> createState() => _PaymentScreenState();
}

class _PaymentScreenState extends State<PaymentScreen> {
  PaymentMethod _method = PaymentMethod.upi;
  PaymentsController? _controller;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _controller = context.read<PaymentsController>();
  }

  @override
  void dispose() {
    _controller?.reset();
    super.dispose();
  }

  Future<void> _pay() async {
    final controller = context.read<PaymentsController>();
    final order = await controller.openRideCheckout(widget.ride.id);
    if (!mounted || order == null) return;

    // In a live deployment this is where a Razorpay checkout sheet would open.
    // In sandbox mode the backend issues a genuine signature and verifies it.
    await controller.completeOpenOrder();
  }

  Future<void> _payWithPlan() async {
    await context.read<PaymentsController>().settleWithPlan(widget.ride.id);
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<PaymentsController>();
    final stage = controller.stage;

    return Scaffold(
      appBar: AppBar(title: const Text('Payment')),
      body: switch (stage) {
        CheckoutStage.openingOrder ||
        CheckoutStage.verifying =>
          const _Processing(),
        CheckoutStage.succeeded => _Success(
            payment: controller.settled!,
            ride: widget.ride,
          ),
        CheckoutStage.failed => _Failure(
            message: controller.error ?? 'The payment did not go through.',
            onRetry: () {
              controller.reset();
              setState(() {});
            },
          ),
        _ => _FareSummary(
            ride: widget.ride,
            method: _method,
            onMethodChanged: (method) => setState(() => _method = method),
            onPay: _pay,
            onPayWithPlan: _payWithPlan,
          ),
      },
    );
  }
}

/// Step 1: what is owed, and how it will be paid.
class _FareSummary extends StatelessWidget {
  const _FareSummary({
    required this.ride,
    required this.method,
    required this.onMethodChanged,
    required this.onPay,
    required this.onPayWithPlan,
  });

  final Ride ride;
  final PaymentMethod method;
  final ValueChanged<PaymentMethod> onMethodChanged;
  final VoidCallback onPay;
  final VoidCallback onPayWithPlan;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final plan = context.watch<SubscriptionsController>().active;
    final controller = context.watch<PaymentsController>();

    return Column(
      children: [
        Expanded(
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              // The amount, given the weight it deserves.
              Container(
                width: double.infinity,
                padding: const EdgeInsets.symmetric(vertical: 28),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(16),
                ),
                child: Column(
                  children: [
                    Text(
                      'AMOUNT DUE',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: scheme.outline,
                        letterSpacing: 1,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      rupees(ride.fareAmount),
                      key: const Key('payment-amount'),
                      style: theme.textTheme.displaySmall?.copyWith(
                        fontWeight: FontWeight.w700,
                        color: scheme.primary,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'Fixed fare · set when you booked',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.outline,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 16),

              Card(
                margin: EdgeInsets.zero,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: TripRoute(
                    pickup: ride.pickupAddress,
                    destination: ride.dropoffAddress,
                    dense: true,
                  ),
                ),
              ),
              const SizedBox(height: 16),

              if (plan != null) ...[
                _PlanCoverCard(plan: plan, onUse: onPayWithPlan),
                const SizedBox(height: 16),
              ],

              Text(
                'Payment method',
                style: theme.textTheme.titleSmall?.copyWith(
                  color: scheme.outline,
                ),
              ),
              const SizedBox(height: 8),
              for (final option in [
                PaymentMethod.upi,
                PaymentMethod.card,
                PaymentMethod.wallet,
              ])
                _MethodTile(
                  method: option,
                  selected: option == method,
                  onTap: () => onMethodChanged(option),
                ),

              if (controller.error != null) ...[
                const SizedBox(height: 16),
                ErrorPanel(
                  message: controller.error!,
                  onRetry: controller.clearError,
                ),
              ],

              const SizedBox(height: 16),
              const _SandboxNotice(),
            ],
          ),
        ),
        SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
            child: FilledButton(
              key: const Key('pay-button'),
              onPressed: controller.busy ? null : onPay,
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(54),
              ),
              child: Text('Pay ${rupees(ride.fareAmount)}'),
            ),
          ),
        ),
      ],
    );
  }
}

class _PlanCoverCard extends StatelessWidget {
  const _PlanCoverCard({required this.plan, required this.onUse});

  final Subscription plan;
  final VoidCallback onUse;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Container(
      key: const Key('plan-cover-card'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: scheme.primaryContainer,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.card_membership, color: scheme.onPrimaryContainer),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'You have a monthly plan',
                  style: theme.textTheme.titleSmall?.copyWith(
                    color: scheme.onPrimaryContainer,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            '${plan.route} · ${plan.scheduleSummary}',
            style: theme.textTheme.bodySmall?.copyWith(
              color: scheme.onPrimaryContainer,
            ),
          ),
          const SizedBox(height: 10),
          OutlinedButton(
            key: const Key('use-plan-button'),
            onPressed: onUse,
            style: OutlinedButton.styleFrom(
              foregroundColor: scheme.onPrimaryContainer,
              side: BorderSide(color: scheme.onPrimaryContainer),
            ),
            child: const Text('Use my plan instead'),
          ),
        ],
      ),
    );
  }
}

class _MethodTile extends StatelessWidget {
  const _MethodTile({
    required this.method,
    required this.selected,
    required this.onTap,
  });

  final PaymentMethod method;
  final bool selected;
  final VoidCallback onTap;

  IconData get _icon => switch (method) {
        PaymentMethod.upi => Icons.qr_code_2,
        PaymentMethod.card => Icons.credit_card,
        PaymentMethod.wallet => Icons.account_balance_wallet_outlined,
        PaymentMethod.subscription => Icons.card_membership,
      };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
          decoration: BoxDecoration(
            border: Border.all(
              color: selected ? scheme.primary : scheme.outlineVariant,
              width: selected ? 2 : 1,
            ),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Row(
            children: [
              Icon(_icon, size: 20, color: scheme.outline),
              const SizedBox(width: 14),
              Expanded(
                child: Text(method.label, style: theme.textTheme.bodyLarge),
              ),
              Icon(
                selected
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked,
                size: 20,
                color: selected ? scheme.primary : scheme.outlineVariant,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Step 2: work in progress.
class _Processing extends StatelessWidget {
  const _Processing();

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Center(
      key: const Key('payment-processing'),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const SizedBox(
            width: 34,
            height: 34,
            child: CircularProgressIndicator(strokeWidth: 3),
          ),
          const SizedBox(height: 18),
          Text('Verifying your payment…', style: theme.textTheme.titleMedium),
          const SizedBox(height: 6),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 40),
            child: Text(
              'The result is being confirmed on the server.',
              textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.outline,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Step 3a: the receipt.
class _Success extends StatelessWidget {
  const _Success({required this.payment, required this.ride});

  final Payment payment;
  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Column(
      children: [
        Expanded(
          child: ListView(
            padding: const EdgeInsets.all(20),
            children: [
              const SizedBox(height: 12),
              Center(
                child: Container(
                  padding: const EdgeInsets.all(18),
                  decoration: BoxDecoration(
                    color: scheme.primaryContainer,
                    shape: BoxShape.circle,
                  ),
                  child: Icon(
                    Icons.check_rounded,
                    size: 40,
                    color: scheme.onPrimaryContainer,
                  ),
                ),
              ),
              const SizedBox(height: 18),
              Center(
                child: Text(
                  payment.coveredByPlan
                      ? 'Covered by your plan'
                      : 'Payment successful',
                  key: const Key('payment-success'),
                  style: theme.textTheme.headlineSmall,
                ),
              ),
              const SizedBox(height: 4),
              Center(
                child: Text(
                  rupees(payment.amount),
                  style: theme.textTheme.titleLarge?.copyWith(
                    fontWeight: FontWeight.w700,
                    color: scheme.primary,
                  ),
                ),
              ),
              const SizedBox(height: 26),
              PaymentReceiptCard(payment: payment),
              const SizedBox(height: 16),
              const _SandboxNotice(),
            ],
          ),
        ),
        SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
            child: FilledButton(
              onPressed: () => Navigator.of(context).pop(payment),
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(52),
              ),
              child: const Text('Done'),
            ),
          ),
        ),
      ],
    );
  }
}

/// Step 3b: it did not work.
class _Failure extends StatelessWidget {
  const _Failure({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Container(
            padding: const EdgeInsets.all(18),
            decoration: BoxDecoration(
              color: scheme.errorContainer,
              shape: BoxShape.circle,
            ),
            child: Icon(
              Icons.close_rounded,
              size: 38,
              color: scheme.onErrorContainer,
            ),
          ),
          const SizedBox(height: 18),
          Text(
            'Payment not completed',
            key: const Key('payment-failed'),
            style: theme.textTheme.headlineSmall,
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 8),
          Text(
            message,
            textAlign: TextAlign.center,
            style: theme.textTheme.bodyMedium?.copyWith(color: scheme.outline),
          ),
          const SizedBox(height: 8),
          Text(
            'Nothing has been charged.',
            textAlign: TextAlign.center,
            style: theme.textTheme.bodySmall?.copyWith(color: scheme.outline),
          ),
          const SizedBox(height: 26),
          FilledButton(
            key: const Key('payment-retry'),
            onPressed: onRetry,
            style: FilledButton.styleFrom(minimumSize: const Size(200, 50)),
            child: const Text('Try again'),
          ),
          TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Not now'),
          ),
        ],
      ),
    );
  }
}

/// The receipt body, reused by the success screen and the history detail.
class PaymentReceiptCard extends StatelessWidget {
  const PaymentReceiptCard({required this.payment, super.key});

  final Payment payment;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Card(
      key: const Key('payment-receipt'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'RECEIPT',
              style: theme.textTheme.labelSmall?.copyWith(
                color: scheme.outline,
                letterSpacing: 1,
              ),
            ),
            const SizedBox(height: 12),
            _Row(label: 'Reference', value: payment.reference),
            _Row(label: 'Amount', value: rupees(payment.amount)),
            _Row(label: 'Status', value: payment.stateLabel),
            _Row(label: 'Method', value: payment.methodLabel),
            if (payment.rideSummary != null)
              _Row(label: 'Ride', value: payment.rideSummary!),
            if (payment.subscriptionId != null)
              const _Row(label: 'For', value: 'Monthly commute plan'),
            _Row(
              label: 'Date',
              value: friendlyDateTime(payment.paidAt ?? payment.createdAt),
            ),
            if (payment.gatewayPaymentId.isNotEmpty)
              _Row(label: 'Transaction', value: payment.gatewayPaymentId),
            if (payment.failureReason.isNotEmpty)
              _Row(label: 'Reason', value: payment.failureReason),
          ],
        ),
      ),
    );
  }
}

class _Row extends StatelessWidget {
  const _Row({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 104,
            child: Text(
              label,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.colorScheme.outline,
              ),
            ),
          ),
          Expanded(
            child: Text(
              value,
              textAlign: TextAlign.right,
              style: theme.textTheme.bodyLarge,
            ),
          ),
        ],
      ),
    );
  }
}

/// Says plainly that this is test money.
class _SandboxNotice extends StatelessWidget {
  const _SandboxNotice();

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Container(
      key: const Key('sandbox-notice'),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: scheme.tertiaryContainer,
        borderRadius: BorderRadius.circular(10),
      ),
      child: Row(
        children: [
          Icon(Icons.science_outlined,
              size: 18, color: scheme.onTertiaryContainer),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              'Test mode — no real money moves. Payments are recorded and '
              'verified, but no card is ever charged.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: scheme.onTertiaryContainer,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
