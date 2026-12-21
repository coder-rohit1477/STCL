import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/domain/generated.dart';
import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../complaints/complaints_screen.dart';
import '../ratings/models/ride_rating.dart';
import '../ratings/rating_card.dart';
import '../rides/models/ride.dart';
import '../rides/ride_controllers.dart';
import '../maps/ride_map_view.dart';
import '../payments/payment_screen.dart';
import '../payments/payments_controller.dart';
import '../safety/sos_button.dart';
import 'live_tracking_card.dart';

/// The live view of a student's ride.
///
/// The driver's acceptance is not simulated here: pull-to-refresh (or the
/// refresh button) re-reads the ride from the backend, and the driver block
/// appears because the database says a driver was assigned.
class RideDetailsScreen extends StatefulWidget {
  const RideDetailsScreen({required this.rideId, super.key});

  final String rideId;

  @override
  State<RideDetailsScreen> createState() => _RideDetailsScreenState();
}

class _RideDetailsScreenState extends State<RideDetailsScreen> {
  /// Held directly rather than looked up in `dispose()`: reading an inherited
  /// widget from a deactivated element throws, which would leave the polling
  /// timer running after the student navigates away.
  RideTrackingController? _tracking;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<StudentRidesController>().refreshActiveRide();
      // Start the live feed: one poll now, then pushes over the socket (or
      // polling while it is down). This screen only renders what comes back.
      _tracking?.start(widget.rideId);
      // Payment history tells us whether this ride is already settled.
      context.read<PaymentsController>().refreshHistory();
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _tracking = context.read<RideTrackingController>();
  }

  @override
  void dispose() {
    // Stop polling when the student leaves — the controller outlives the screen.
    _tracking?.stop();
    super.dispose();
  }

  Future<void> _refresh() async {
    await context.read<StudentRidesController>().refreshActiveRide();
    if (!mounted) return;
    await _tracking?.pollOnce();
  }

  Future<void> _confirmCancel(Ride ride) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Cancel this ride?'),
        content: Text(
          ride.hasDriver
              ? '${ride.driver!.fullName} has already been assigned. '
                  'They will be told you cancelled.'
              : 'We will stop looking for a driver.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Keep ride'),
          ),
          FilledButton(
            key: const Key('confirm-student-cancel'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Cancel ride'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    final controller = context.read<StudentRidesController>();
    final ok = await controller.cancel(reason: 'Cancelled by student');
    if (!mounted) return;

    if (!ok) {
      showSnack(context, controller.error ?? 'Could not cancel that ride.');
      return;
    }
    _tracking?.stop();
    showSnack(context, 'Your ride has been cancelled.');
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<StudentRidesController>();
    final ride = controller.activeRide;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Your ride'),
        actions: [
          if (ride != null && ride.isCancellable)
            IconButton(
              key: const Key('student-cancel-button'),
              tooltip: 'Cancel ride',
              onPressed: controller.busy ? null : () => _confirmCancel(ride),
              icon: const Icon(Icons.cancel_outlined),
            ),
          IconButton(
            key: const Key('refresh-ride-button'),
            tooltip: 'Refresh',
            onPressed: controller.busy ? null : _refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (controller.error != null) ...[
              ErrorPanel(message: controller.error!, onRetry: _refresh),
              const SizedBox(height: 16),
            ],
            if (ride == null)
              const Padding(
                padding: EdgeInsets.only(top: 60),
                child: EmptyState(
                  icon: Icons.directions_car_outlined,
                  title: 'No active ride',
                  description:
                      'Book a ride and it will appear here while it is in '
                      'progress.',
                ),
              )
            else
              ..._rideBody(context, ride),
          ],
        ),
      ),
    );
  }

  List<Widget> _rideBody(BuildContext context, Ride ride) {
    final theme = Theme.of(context);
    final tracking = context.watch<RideTrackingController>();
    return [
      // The map leads: it is what a student opens this screen to see.
      if (tracking.track != null) ...[
        RideMapView(
          map: tracking.track!.map,
          pickupLabel: ride.pickupAddress,
          dropoffLabel: ride.dropoffAddress,
        ),
        const SizedBox(height: 12),
      ],
      _StatusBanner(ride: ride),
      if (tracking.track != null && !ride.isTerminal) ...[
        const SizedBox(height: 12),
        LiveTrackingCard(
          track: tracking.track!,
          mode: tracking.mode,
          lastPolledAt: tracking.lastPolledAt,
          onRefresh: tracking.busy ? null : tracking.pollOnce,
        ),
      ],
      const SizedBox(height: 16),
      Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: TripRoute(
            pickup: ride.pickupAddress,
            destination: ride.dropoffAddress,
          ),
        ),
      ),
      const SizedBox(height: 12),
      Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            children: [
              _DetailRow(
                icon: Icons.schedule,
                label: ride.isScheduled ? 'Scheduled pickup' : 'Requested',
                value: friendlyDateTime(ride.pickupAt),
              ),
              _DetailRow(
                icon: Icons.receipt_long_outlined,
                label: 'Fare (fixed)',
                value: rupees(ride.fareAmount),
              ),
              _DetailRow(
                icon: Icons.confirmation_number_outlined,
                label: 'Booking ref',
                value: ride.id.split('-').first,
              ),
            ],
          ),
        ),
      ),
      const SizedBox(height: 12),
      if (ride.hasDriver)
        _DriverCard(ride: ride)
      else
        Card(
          margin: EdgeInsets.zero,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Text(
                    'Waiting for a driver to accept. Pull down to refresh.',
                    style: theme.textTheme.bodyMedium,
                  ),
                ),
              ],
            ),
          ),
        ),
      // The SOS button sits with the live ride, not buried in a menu — the
      // SRS asks for it to be prominent and reachable in one tap.
      if (!ride.isTerminal) ...[
        const SizedBox(height: 20),
        SosButton(ride: ride, track: tracking.track),
      ],
      if (ride.isTerminal) ...[
        const SizedBox(height: 12),
        _TerminalNotice(ride: ride),
      ],
      if (ride.isCompleted) ...[
        const SizedBox(height: 12),
        _PayCard(ride: ride),
      ],
      if (ride.isCompleted && ride.driver != null) ...[
        const SizedBox(height: 12),
        RatingCard(subject: RatingSubject.driverOf(ride)),
      ],
      // Reporting a problem is offered once the ride is over: it is a complaint
      // about what happened, and filing one never changes the ride's state.
      if (ride.isTerminal) ...[
        const SizedBox(height: 12),
        _ReportProblemTile(ride: ride),
      ],
      const SizedBox(height: 20),
      Text(
        'Driver positions come from the ride feed, not from a live GPS device. '
        'ETA is an estimate from a fixed average speed, not traffic data.',
        textAlign: TextAlign.center,
        style: theme.textTheme.bodySmall?.copyWith(
          color: theme.colorScheme.outline,
        ),
      ),
    ];
  }
}

/// Opens the complaint form with this ride already attached.
class _ReportProblemTile extends StatelessWidget {
  const _ReportProblemTile({required this.ride});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: EdgeInsets.zero,
      child: ListTile(
        key: const Key('report-problem-tile'),
        leading: const Icon(Icons.support_agent_outlined),
        title: const Text('Report a problem with this ride'),
        subtitle: const Text('An administrator will review it'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute(
            builder: (_) => ComplaintsScreen(
              rideId: ride.id,
              rideSummary: '${ride.pickupAddress} to ${ride.dropoffAddress}',
            ),
          ),
        ),
      ),
    );
  }
}

/// What the student sees once the ride can no longer change.
class _TerminalNotice extends StatelessWidget {
  const _TerminalNotice({required this.ride});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final cancelled = ride.isCancelled;
    final byDriver = ride.cancelledByRole == Role.driver;

    return Container(
      key: const Key('student-terminal-notice'),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: cancelled ? scheme.errorContainer : scheme.primaryContainer,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          Icon(
            cancelled ? Icons.cancel : Icons.check_circle,
            color:
                cancelled ? scheme.onErrorContainer : scheme.onPrimaryContainer,
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              cancelled
                  ? byDriver
                      ? 'Your driver cancelled this ride. You can book another.'
                      : 'You cancelled this ride.'
                  : 'Ride complete. Thanks for travelling with STCL.',
              style: TextStyle(
                color: cancelled
                    ? scheme.onErrorContainer
                    : scheme.onPrimaryContainer,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Settlement for a finished ride.
///
/// Reads payment history to decide what to show, so a ride that is already
/// paid for shows a receipt rather than another chance to pay.
class _PayCard extends StatelessWidget {
  const _PayCard({required this.ride});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final paid = context.watch<PaymentsController>().paymentFor(ride.id);

    if (paid != null) {
      return Container(
        key: const Key('ride-paid-card'),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: scheme.surfaceContainerHighest,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          children: [
            Icon(Icons.receipt_long, color: scheme.primary),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                'Paid ${rupees(paid.amount)} by ${paid.methodLabel}.',
                style: theme.textTheme.bodyMedium,
              ),
            ),
          ],
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        FilledButton.icon(
          key: const Key('pay-for-ride-button'),
          onPressed: () => Navigator.of(context).push(
            MaterialPageRoute(builder: (_) => PaymentScreen(ride: ride)),
          ),
          icon: const Icon(Icons.payments_outlined),
          label: Text('Pay ${rupees(ride.fareAmount)}'),
        ),
        const SizedBox(height: 6),
        Text(
          'Fixed fare, set when you booked.',
          textAlign: TextAlign.center,
          style: theme.textTheme.bodySmall?.copyWith(color: scheme.outline),
        ),
      ],
    );
  }
}

class _StatusBanner extends StatelessWidget {
  const _StatusBanner({required this.ride});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          colors: [scheme.primary, scheme.primary.withValues(alpha: 0.72)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              RideStateChip(state: ride.state, label: ride.stateLabel),
              const Spacer(),
              Text(
                ride.rideTypeLabel,
                style: theme.textTheme.labelMedium
                    ?.copyWith(color: scheme.onPrimary),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            rideStateHint(ride.state),
            key: const Key('ride-state-hint'),
            style: theme.textTheme.titleMedium?.copyWith(
              color: scheme.onPrimary,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}

class _DriverCard extends StatelessWidget {
  const _DriverCard({required this.ride});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final driver = ride.driver!;
    final vehicle = ride.vehicle;

    return Card(
      key: const Key('driver-card'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('YOUR DRIVER',
                style: theme.textTheme.labelSmall
                    ?.copyWith(color: theme.colorScheme.outline)),
            const SizedBox(height: 12),
            Row(
              children: [
                CircleAvatar(
                  radius: 24,
                  backgroundColor: theme.colorScheme.primaryContainer,
                  child: Text(
                    driver.fullName.isEmpty ? '?' : driver.fullName[0],
                    style: TextStyle(
                      color: theme.colorScheme.onPrimaryContainer,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(driver.fullName,
                          key: const Key('driver-name'),
                          style: theme.textTheme.titleMedium),
                      if (driver.averageRating != null)
                        Row(
                          children: [
                            const Icon(Icons.star, size: 14),
                            const SizedBox(width: 4),
                            Text(driver.averageRating!,
                                style: theme.textTheme.bodySmall),
                          ],
                        ),
                      Text(driver.phone, style: theme.textTheme.bodySmall),
                    ],
                  ),
                ),
              ],
            ),
            if (vehicle != null) ...[
              const Divider(height: 28),
              Row(
                children: [
                  Icon(Icons.directions_car, color: theme.colorScheme.outline),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(vehicle.describe,
                            style: theme.textTheme.bodyLarge),
                        Text(
                          vehicle.registrationNumber,
                          key: const Key('vehicle-registration'),
                          style: theme.textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w700,
                            letterSpacing: 1.1,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _DetailRow extends StatelessWidget {
  const _DetailRow({
    required this.icon,
    required this.label,
    required this.value,
  });

  final IconData icon;
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: Row(
        children: [
          Icon(icon, size: 18, color: theme.colorScheme.outline),
          const SizedBox(width: 12),
          Expanded(
            child: Text(label,
                style: theme.textTheme.bodyMedium
                    ?.copyWith(color: theme.colorScheme.outline)),
          ),
          Text(value, style: theme.textTheme.bodyLarge),
        ],
      ),
    );
  }
}
