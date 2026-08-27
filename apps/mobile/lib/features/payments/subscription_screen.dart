import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/domain/generated.dart';
import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/trip_route.dart';
import '../rides/models/place.dart';
import 'models/subscription.dart';
import 'payments_controller.dart';

/// Monthly Commute: the overview of a student's plans.
class SubscriptionScreen extends StatefulWidget {
  const SubscriptionScreen({super.key});

  @override
  State<SubscriptionScreen> createState() => _SubscriptionScreenState();
}

class _SubscriptionScreenState extends State<SubscriptionScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<SubscriptionsController>().refresh();
    });
  }

  Future<void> _refresh() => context.read<SubscriptionsController>().refresh();

  void _create() {
    Navigator.of(context)
        .push(
      MaterialPageRoute(builder: (_) => const CreateSubscriptionScreen()),
    )
        .then((_) {
      if (mounted) _refresh();
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<SubscriptionsController>();
    final theme = Theme.of(context);
    final active = controller.active;
    final others =
        controller.plans.where((plan) => plan.id != active?.id).toList();

    return Scaffold(
      appBar: AppBar(title: const Text('Monthly commute')),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 100),
          children: [
            if (controller.error != null) ...[
              ErrorPanel(message: controller.error!, onRetry: _refresh),
              const SizedBox(height: 16),
            ],
            if (active != null) ...[
              Text('Active plan', style: theme.textTheme.titleMedium),
              const SizedBox(height: 8),
              SubscriptionCard(plan: active, highlight: true),
              const SizedBox(height: 22),
            ] else if (!controller.busy) ...[
              _NoPlanCard(onStart: _create),
              const SizedBox(height: 22),
            ],
            if (others.isNotEmpty) ...[
              Text('Other plans', style: theme.textTheme.titleMedium),
              const SizedBox(height: 8),
              for (final plan in others)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: SubscriptionCard(plan: plan),
                ),
            ],
            const SizedBox(height: 16),
            Text(
              'A plan covers rides on its route while it is active. Billing is '
              'not automatic in this prototype — a plan is activated by one '
              'test payment and runs for one month.',
              textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.outline,
              ),
            ),
          ],
        ),
      ),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('new-plan-button'),
        onPressed: _create,
        icon: const Icon(Icons.add),
        label: const Text('New plan'),
      ),
    );
  }
}

class _NoPlanCard extends StatelessWidget {
  const _NoPlanCard({required this.onStart});

  final VoidCallback onStart;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Container(
      key: const Key('no-plan-card'),
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.calendar_month_outlined, color: scheme.primary),
          const SizedBox(height: 12),
          Text('No monthly plan yet', style: theme.textTheme.titleMedium),
          const SizedBox(height: 6),
          Text(
            'If you take the same trip most days, a monthly plan works out '
            'cheaper than paying each time.',
            style: theme.textTheme.bodyMedium?.copyWith(color: scheme.outline),
          ),
          const SizedBox(height: 14),
          FilledButton(
            key: const Key('start-plan-button'),
            onPressed: onStart,
            child: const Text('Set up a plan'),
          ),
        ],
      ),
    );
  }
}

/// One plan, as a card.
class SubscriptionCard extends StatelessWidget {
  const SubscriptionCard({
    required this.plan,
    this.highlight = false,
    super.key,
  });

  final Subscription plan;
  final bool highlight;

  (Color, Color) _colours(ColorScheme scheme) => switch (plan.state) {
        SubscriptionState.active => (
            scheme.primaryContainer,
            scheme.onPrimaryContainer,
          ),
        SubscriptionState.pending => (
            scheme.tertiaryContainer,
            scheme.onTertiaryContainer,
          ),
        SubscriptionState.expired => (
            scheme.surfaceContainerHighest,
            scheme.onSurface,
          ),
        SubscriptionState.cancelled => (
            scheme.errorContainer,
            scheme.onErrorContainer,
          ),
      };

  Future<void> _cancel(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Cancel this plan?'),
        content: Text(
          'Rides on ${plan.route} will go back to being paid one at a time.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Keep plan'),
          ),
          FilledButton(
            key: const Key('confirm-cancel-plan'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Cancel plan'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) return;

    final controller = context.read<SubscriptionsController>();
    final ok = await controller.cancel(plan.id);
    if (!context.mounted) return;
    showSnack(
      context,
      ok
          ? 'Plan cancelled.'
          : controller.error ?? 'Could not cancel that plan.',
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final (background, foreground) = _colours(scheme);

    return Container(
      key: const Key('subscription-card'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: highlight ? background : scheme.surface,
        borderRadius: BorderRadius.circular(16),
        border: highlight ? null : Border.all(color: scheme.outlineVariant),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: highlight
                      ? scheme.surface.withValues(alpha: 0.7)
                      : background,
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  plan.stateLabel,
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: highlight ? foreground : foreground,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              const Spacer(),
              Text(
                rupees(plan.amount),
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                  color: highlight ? foreground : null,
                ),
              ),
              Text(
                ' /month',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: highlight ? foreground : scheme.outline,
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          TripRoute(
            pickup: plan.pickupAddress,
            destination: plan.dropoffAddress,
            dense: true,
          ),
          const Divider(height: 26),
          _Row(
            icon: Icons.event_repeat,
            label: 'Schedule',
            value: plan.scheduleSummary,
            colour: highlight ? foreground : null,
          ),
          _Row(
            icon: Icons.date_range,
            label: 'Period',
            value:
                '${friendlyDate(plan.periodStart)} – ${friendlyDate(plan.periodEnd)}',
            colour: highlight ? foreground : null,
          ),
          _Row(
            icon: Icons.confirmation_number_outlined,
            label: 'Rides',
            value: plan.ridesRemaining == null
                ? 'Unlimited'
                : '${plan.ridesRemaining} of ${plan.ridesIncluded} left',
            colour: highlight ? foreground : null,
          ),
          if (plan.isCancellable) ...[
            const SizedBox(height: 12),
            OutlinedButton(
              key: const Key('cancel-plan-button'),
              onPressed: () => _cancel(context),
              style: OutlinedButton.styleFrom(
                foregroundColor: highlight ? foreground : scheme.error,
                side: BorderSide(
                  color: highlight ? foreground : scheme.error,
                ),
              ),
              child: const Text('Cancel plan'),
            ),
          ],
        ],
      ),
    );
  }
}

class _Row extends StatelessWidget {
  const _Row({
    required this.icon,
    required this.label,
    required this.value,
    this.colour,
  });

  final IconData icon;
  final String label;
  final String value;
  final Color? colour;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final muted = colour ?? theme.colorScheme.outline;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          Icon(icon, size: 16, color: muted),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              label,
              style: theme.textTheme.bodyMedium?.copyWith(color: muted),
            ),
          ),
          Text(
            value,
            style: theme.textTheme.bodyMedium?.copyWith(color: colour),
          ),
        ],
      ),
    );
  }
}

/// Setting up a plan: route, schedule, price, then payment.
class CreateSubscriptionScreen extends StatefulWidget {
  const CreateSubscriptionScreen({super.key});

  @override
  State<CreateSubscriptionScreen> createState() =>
      _CreateSubscriptionScreenState();
}

class _CreateSubscriptionScreenState extends State<CreateSubscriptionScreen> {
  Place? _pickup = knownPlaces.first;
  Place? _destination;
  final Set<String> _days = {'MON', 'TUE', 'WED', 'THU', 'FRI'};
  TimeOfDay _time = const TimeOfDay(hour: 8, minute: 30);
  String? _problem;

  Future<void> _priceIt() async {
    final pickup = _pickup;
    final destination = _destination;
    if (pickup == null || destination == null || pickup == destination) {
      context.read<SubscriptionsController>().clearQuote();
      return;
    }
    await context.read<SubscriptionsController>().priceRoute(
          pickupAddress: pickup.label,
          pickupLatitude: pickup.latitude,
          pickupLongitude: pickup.longitude,
          dropoffAddress: destination.label,
          dropoffLatitude: destination.latitude,
          dropoffLongitude: destination.longitude,
        );
  }

  String? _validate() {
    if (_destination == null) return 'Choose a destination.';
    if (_pickup == _destination) {
      return 'Pickup and destination cannot be the same place.';
    }
    if (_days.isEmpty) return 'Choose at least one day.';
    return null;
  }

  Future<void> _start() async {
    final problem = _validate();
    setState(() => _problem = problem);
    if (problem != null) return;

    final controller = context.read<SubscriptionsController>();
    final checkout = await controller.startPlan(
      pickupAddress: _pickup!.label,
      pickupLatitude: _pickup!.latitude,
      pickupLongitude: _pickup!.longitude,
      dropoffAddress: _destination!.label,
      dropoffLatitude: _destination!.latitude,
      dropoffLongitude: _destination!.longitude,
      weekdays: _days.toList(),
      pickupTime: '${_time.hour.toString().padLeft(2, '0')}:'
          '${_time.minute.toString().padLeft(2, '0')}',
    );
    if (!mounted) return;

    if (checkout == null) {
      showSnack(context, controller.error ?? 'Could not start that plan.');
      return;
    }

    // A plan is created PENDING. Only a verified payment activates it.
    final activated = await controller.payForCheckout();
    if (!mounted) return;

    if (activated == null) {
      showSnack(context, controller.error ?? 'The payment did not complete.');
      return;
    }
    await showDialog<void>(
      context: context,
      builder: (_) => _PlanActiveDialog(plan: activated),
    );
    if (mounted) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<SubscriptionsController>();
    final theme = Theme.of(context);
    final quote = controller.quote;

    return Scaffold(
      appBar: AppBar(title: const Text('New monthly plan')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 120),
        children: [
          Text(
            'Your route',
            style: theme.textTheme.titleSmall?.copyWith(
              color: theme.colorScheme.outline,
            ),
          ),
          const SizedBox(height: 10),
          _PlaceField(
            key: const Key('plan-pickup'),
            label: 'Pickup',
            icon: Icons.trip_origin,
            value: _pickup,
            onChanged: (place) {
              setState(() => _pickup = place);
              _priceIt();
            },
          ),
          const SizedBox(height: 10),
          _PlaceField(
            key: const Key('plan-destination'),
            label: 'Destination',
            icon: Icons.place_outlined,
            value: _destination,
            onChanged: (place) {
              setState(() => _destination = place);
              _priceIt();
            },
          ),
          const SizedBox(height: 24),
          Text(
            'Which days?',
            style: theme.textTheme.titleSmall?.copyWith(
              color: theme.colorScheme.outline,
            ),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              // Days come from the shared contract, so the chips can never
              // offer a value the backend would reject.
              for (final day in Weekday.values)
                FilterChip(
                  key: Key('day-${day.wire}'),
                  label: Text(day.wire),
                  tooltip: day.label,
                  selected: _days.contains(day.wire),
                  onSelected: (on) => setState(() {
                    if (on) {
                      _days.add(day.wire);
                    } else {
                      _days.remove(day.wire);
                    }
                    _problem = null;
                  }),
                ),
            ],
          ),
          const SizedBox(height: 20),
          ListTile(
            key: const Key('plan-time'),
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.schedule),
            title: const Text('Pickup time'),
            trailing: Text(
              _time.format(context),
              style: theme.textTheme.titleMedium,
            ),
            onTap: () async {
              final picked = await showTimePicker(
                context: context,
                initialTime: _time,
              );
              if (picked != null) setState(() => _time = picked);
            },
          ),
          const SizedBox(height: 20),
          _QuoteCard(quote: quote, busy: controller.busy),
          if (_problem != null) ...[
            const SizedBox(height: 16),
            ErrorPanel(key: const Key('plan-problem'), message: _problem!),
          ],
          if (controller.error != null && _problem == null) ...[
            const SizedBox(height: 16),
            ErrorPanel(
              message: controller.error!,
              onRetry: controller.clearError,
            ),
          ],
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
          child: FilledButton(
            key: const Key('confirm-plan-button'),
            onPressed: controller.busy ? null : _start,
            style: FilledButton.styleFrom(
              minimumSize: const Size.fromHeight(54),
            ),
            child: Text(
              controller.busy
                  ? 'Working…'
                  : quote == null
                      ? 'Start plan'
                      : 'Pay ${rupees(quote.monthlyAmount)} and activate',
            ),
          ),
        ),
      ),
    );
  }
}

class _QuoteCard extends StatelessWidget {
  const _QuoteCard({required this.quote, required this.busy});

  final SubscriptionQuote? quote;
  final bool busy;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(14),
      ),
      child: busy && quote == null
          ? const Row(
              children: [
                SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
                SizedBox(width: 12),
                Text('Pricing your plan…'),
              ],
            )
          : quote == null
              ? Row(
                  children: [
                    Icon(Icons.calculate_outlined, color: scheme.outline),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Text(
                        'Choose a route to see the monthly price.',
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: scheme.outline,
                        ),
                      ),
                    ),
                  ],
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text('Monthly price',
                            style: theme.textTheme.titleSmall),
                        Text(
                          rupees(quote!.monthlyAmount),
                          key: const Key('plan-monthly-amount'),
                          style: theme.textTheme.headlineSmall?.copyWith(
                            fontWeight: FontWeight.w700,
                            color: scheme.primary,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      '${quote!.ridesIncluded} rides · '
                      '${rupees(quote!.perRideFare)} each if paid separately '
                      '(${rupees(quote!.undiscounted)})',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.outline,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 8,
                        vertical: 3,
                      ),
                      decoration: BoxDecoration(
                        color: scheme.primaryContainer,
                        borderRadius: BorderRadius.circular(999),
                      ),
                      child: Text(
                        'Save ${quote!.discountPercent}% · fixed price',
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: scheme.onPrimaryContainer,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  ],
                ),
    );
  }
}

class _PlanActiveDialog extends StatelessWidget {
  const _PlanActiveDialog({required this.plan});

  final Subscription plan;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return AlertDialog(
      key: const Key('plan-active-dialog'),
      icon: Icon(
        Icons.check_circle,
        color: theme.colorScheme.primary,
        size: 34,
      ),
      title: Text(
        plan.isActive ? 'Plan active' : 'Plan ${plan.stateLabel.toLowerCase()}',
      ),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(plan.route),
          const SizedBox(height: 8),
          Text(plan.scheduleSummary, style: theme.textTheme.bodySmall),
          const SizedBox(height: 8),
          Text(
            'Runs until ${friendlyDate(plan.periodEnd)}.',
            style: theme.textTheme.bodySmall,
          ),
        ],
      ),
      actions: [
        FilledButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Done'),
        ),
      ],
    );
  }
}

class _PlaceField extends StatelessWidget {
  const _PlaceField({
    required this.label,
    required this.icon,
    required this.value,
    required this.onChanged,
    super.key,
  });

  final String label;
  final IconData icon;
  final Place? value;
  final ValueChanged<Place?> onChanged;

  @override
  Widget build(BuildContext context) {
    return DropdownButtonFormField<Place>(
      initialValue: value,
      isExpanded: true,
      decoration: InputDecoration(
        labelText: label,
        prefixIcon: Icon(icon),
        border: const OutlineInputBorder(),
      ),
      hint: const Text('Select a location'),
      items: [
        for (final place in knownPlaces)
          DropdownMenuItem(value: place, child: Text(place.label)),
      ],
      onChanged: onChanged,
    );
  }
}
