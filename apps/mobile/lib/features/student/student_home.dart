import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../auth/session.dart';
import '../complaints/complaints_controller.dart';
import '../complaints/complaints_screen.dart';
import '../payments/payment_history_screen.dart';
import '../payments/payments_controller.dart';
import '../payments/subscription_screen.dart';
import '../rides/models/ride.dart';
import '../rides/ride_controllers.dart';
import 'book_ride_screen.dart';
import '../rides/past_ride_screen.dart';
import 'ride_details_screen.dart';
import 'ride_history_screen.dart';

/// Student dashboard — the app's front door.
///
/// Booking is the primary action and sits above everything else. When a ride is
/// live it is promoted to the top, because that is what the student came to
/// check.
class StudentHome extends StatefulWidget {
  const StudentHome({super.key});

  @override
  State<StudentHome> createState() => _StudentHomeState();
}

class _StudentHomeState extends State<StudentHome> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<StudentRidesController>().refresh();
      // The plan tile needs to know whether one is already running.
      context.read<SubscriptionsController>().refresh();
      context.read<PaymentsController>().refreshHistory();
      context.read<ComplaintsController>().refresh();
    });
  }

  Future<void> _refresh() async {
    await context.read<StudentRidesController>().refresh();
    if (!mounted) return;
    await context.read<SubscriptionsController>().refresh();
    if (!mounted) return;
    await context.read<PaymentsController>().refreshHistory();
    if (!mounted) return;
    await context.read<ComplaintsController>().refresh();
  }

  void _open(Widget screen) {
    Navigator.of(context)
        .push(MaterialPageRoute(builder: (_) => screen))
        .then((_) {
      if (mounted) _refresh();
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<StudentRidesController>();
    final plans = context.watch<SubscriptionsController>();
    final payments = context.watch<PaymentsController>();
    final complaints = context.watch<ComplaintsController>();
    final name = context.watch<Session>().fullName ?? 'there';
    final active = controller.activeRide;
    final plan = plans.active;

    return RefreshIndicator(
      onRefresh: _refresh,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
        children: [
          Text(
            'Hi ${name.split(' ').first}',
            style: Theme.of(context).textTheme.headlineMedium,
          ),
          const SizedBox(height: 2),
          Text(
            'Where are you heading today?',
            style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                  color: Theme.of(context).colorScheme.outline,
                ),
          ),
          const SizedBox(height: 20),

          if (controller.error != null) ...[
            ErrorPanel(message: controller.error!, onRetry: _refresh),
            const SizedBox(height: 16),
          ],

          if (active != null) ...[
            _ActiveRideBanner(
              ride: active,
              onTap: () => _open(RideDetailsScreen(rideId: active.id)),
            ),
            const SizedBox(height: 20),
          ],

          // Primary actions.
          Row(
            children: [
              Expanded(
                child: _ActionTile(
                  key: const Key('book-now-action'),
                  icon: Icons.bolt,
                  title: 'Book now',
                  subtitle: 'Ride right away',
                  emphasised: true,
                  onTap: () => _open(const BookRideScreen()),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _ActionTile(
                  key: const Key('schedule-ride-action'),
                  icon: Icons.event,
                  title: 'Schedule',
                  subtitle: 'Plan a later ride',
                  onTap: () => _open(const BookRideScreen()),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: _ActionTile(
                  key: const Key('monthly-commute-action'),
                  icon: Icons.calendar_month,
                  title: 'Monthly commute',
                  subtitle: plan == null
                      ? 'Save on daily trips'
                      : '${plan.ridesRemaining ?? 0} rides left',
                  onTap: () => _open(const SubscriptionScreen()),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _ActionTile(
                  key: const Key('payments-action'),
                  icon: Icons.receipt_long,
                  title: 'Payments',
                  subtitle: payments.history.isEmpty
                      ? 'Nothing paid yet'
                      : '${payments.history.length} '
                          '${payments.history.length == 1 ? 'payment' : 'payments'}',
                  onTap: () => _open(const PaymentHistoryScreen()),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          _ActionTile(
            key: const Key('view-history-action'),
            icon: Icons.history,
            title: 'Ride history',
            subtitle: '${controller.history.length} '
                '${controller.history.length == 1 ? 'ride' : 'rides'} so far',
            wide: true,
            onTap: () => _open(const RideHistoryScreen()),
          ),
          const SizedBox(height: 12),
          _ActionTile(
            key: const Key('complaints-action'),
            icon: Icons.support_agent_outlined,
            title: 'Report a problem',
            subtitle: complaints.items.isEmpty
                ? 'Tell an administrator if something went wrong'
                : complaints.hasOpen
                    ? '${complaints.open.length} open · '
                        '${complaints.closed.length} answered'
                    : '${complaints.items.length} answered',
            wide: true,
            onTap: () => _open(const ComplaintsScreen()),
          ),

          const SizedBox(height: 28),
          Row(
            children: [
              Text('Recent rides',
                  style: Theme.of(context).textTheme.titleMedium),
              const Spacer(),
              if (controller.history.length > 3)
                TextButton(
                  onPressed: () => _open(const RideHistoryScreen()),
                  child: const Text('See all'),
                ),
            ],
          ),
          const SizedBox(height: 8),
          if (controller.history.isEmpty)
            const EmptyState(
              icon: Icons.directions_car_outlined,
              title: 'No rides yet',
              description: 'Book your first ride to get started.',
            )
          else
            for (final ride in controller.history.take(3))
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: RideHistoryCard(
                  ride: ride,
                  onTap: !ride.isTerminal
                      ? () => _open(RideDetailsScreen(rideId: ride.id))
                      : opensPastRide(ride)
                          ? () => _open(PastRideScreen(ride: ride))
                          : null,
                ),
              ),
        ],
      ),
    );
  }
}

/// Promotes the in-flight ride to the top of the dashboard.
class _ActiveRideBanner extends StatelessWidget {
  const _ActiveRideBanner({required this.ride, required this.onTap});

  final Ride ride;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return InkWell(
      key: const Key('active-ride-banner'),
      onTap: onTap,
      borderRadius: BorderRadius.circular(16),
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: scheme.primaryContainer,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                RideStateChip(state: ride.state, label: ride.stateLabel),
                const Spacer(),
                Icon(Icons.chevron_right, color: scheme.onPrimaryContainer),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              rideStateHint(ride.state),
              style: theme.textTheme.titleSmall?.copyWith(
                color: scheme.onPrimaryContainer,
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 12),
            TripRoute(
              pickup: ride.pickupAddress,
              destination: ride.dropoffAddress,
              dense: true,
            ),
            if (ride.driver != null) ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  Icon(Icons.person,
                      size: 15, color: scheme.onPrimaryContainer),
                  const SizedBox(width: 6),
                  Text(
                    ride.driver!.fullName,
                    style: theme.textTheme.bodyMedium
                        ?.copyWith(color: scheme.onPrimaryContainer),
                  ),
                  if (ride.vehicle != null) ...[
                    const SizedBox(width: 12),
                    Icon(Icons.directions_car,
                        size: 15, color: scheme.onPrimaryContainer),
                    const SizedBox(width: 6),
                    Text(
                      ride.vehicle!.registrationNumber,
                      style: theme.textTheme.bodyMedium
                          ?.copyWith(color: scheme.onPrimaryContainer),
                    ),
                  ],
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ActionTile extends StatelessWidget {
  const _ActionTile({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
    this.emphasised = false,
    this.wide = false,
    super.key,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;
  final bool emphasised;
  final bool wide;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final background =
        emphasised ? scheme.primary : scheme.surfaceContainerHighest;
    final foreground = emphasised ? scheme.onPrimary : scheme.onSurface;

    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(14),
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: background,
          borderRadius: BorderRadius.circular(14),
        ),
        child: wide
            ? Row(
                children: [
                  Icon(icon, color: foreground),
                  const SizedBox(width: 14),
                  Expanded(child: _labels(theme, foreground)),
                  Icon(Icons.chevron_right, color: foreground),
                ],
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(icon, color: foreground),
                  const SizedBox(height: 12),
                  _labels(theme, foreground),
                ],
              ),
      ),
    );
  }

  Widget _labels(ThemeData theme, Color foreground) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: theme.textTheme.titleMedium
                ?.copyWith(color: foreground, fontWeight: FontWeight.w600),
          ),
          Text(
            subtitle,
            style: theme.textTheme.bodySmall
                ?.copyWith(color: foreground.withValues(alpha: 0.8)),
          ),
        ],
      );
}
