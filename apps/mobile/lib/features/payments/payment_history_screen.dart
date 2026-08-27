import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/domain/generated.dart';
import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import 'models/payment.dart';
import 'payment_screen.dart';
import 'payments_controller.dart';

/// Every payment this student has made, with a receipt behind each row.
class PaymentHistoryScreen extends StatefulWidget {
  const PaymentHistoryScreen({super.key});

  @override
  State<PaymentHistoryScreen> createState() => _PaymentHistoryScreenState();
}

class _PaymentHistoryScreenState extends State<PaymentHistoryScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<PaymentsController>().refreshHistory();
    });
  }

  Future<void> _refresh() =>
      context.read<PaymentsController>().refreshHistory();

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<PaymentsController>();

    return Scaffold(
      appBar: AppBar(title: const Text('Payments')),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (controller.error != null) ...[
              ErrorPanel(message: controller.error!, onRetry: _refresh),
              const SizedBox(height: 16),
            ],
            if (controller.history.isEmpty && !controller.busy)
              const Padding(
                padding: EdgeInsets.only(top: 60),
                child: EmptyState(
                  icon: Icons.receipt_long_outlined,
                  title: 'No payments yet',
                  description:
                      'Fares and monthly plans you pay for will appear here '
                      'with a receipt.',
                ),
              )
            else
              for (final payment in controller.history)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: PaymentRow(
                    payment: payment,
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) => PaymentDetailScreen(payment: payment),
                      ),
                    ),
                  ),
                ),
          ],
        ),
      ),
    );
  }
}

/// One payment in the list.
class PaymentRow extends StatelessWidget {
  const PaymentRow({required this.payment, this.onTap, super.key});

  final Payment payment;
  final VoidCallback? onTap;

  (Color, Color, IconData) _appearance(ColorScheme scheme) =>
      switch (payment.state) {
        PaymentState.paid => (
            scheme.primaryContainer,
            scheme.onPrimaryContainer,
            Icons.check_circle_outline,
          ),
        PaymentState.pending => (
            scheme.tertiaryContainer,
            scheme.onTertiaryContainer,
            Icons.schedule,
          ),
        PaymentState.failed => (
            scheme.errorContainer,
            scheme.onErrorContainer,
            Icons.error_outline,
          ),
        PaymentState.refunded => (
            scheme.secondaryContainer,
            scheme.onSecondaryContainer,
            Icons.undo,
          ),
      };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final (background, foreground, icon) = _appearance(scheme);

    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            children: [
              Container(
                padding: const EdgeInsets.all(9),
                decoration: BoxDecoration(
                  color: background,
                  shape: BoxShape.circle,
                ),
                child: Icon(icon, size: 18, color: foreground),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      payment.settlesRide
                          ? payment.rideSummary ?? 'Ride'
                          : 'Monthly commute plan',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodyLarge,
                    ),
                    const SizedBox(height: 2),
                    Text(
                      '${payment.stateLabel} · ${payment.methodLabel} · '
                      '${friendlyDateTime(payment.paidAt ?? payment.createdAt)}',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.outline,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Text(
                rupees(payment.amount),
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// The receipt for one payment.
class PaymentDetailScreen extends StatelessWidget {
  const PaymentDetailScreen({required this.payment, super.key});

  final Payment payment;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: Text('Receipt ${payment.reference}')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          PaymentReceiptCard(payment: payment),
          const SizedBox(height: 16),
          Text(
            payment.isSandbox
                ? 'Test-mode transaction. No real money moved.'
                : 'Live transaction.',
            textAlign: TextAlign.center,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.outline,
            ),
          ),
        ],
      ),
    );
  }
}
