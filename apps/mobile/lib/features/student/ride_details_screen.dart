import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../rides/models/ride.dart';
import '../rides/ride_controllers.dart';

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
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _refresh());
  }

  Future<void> _refresh() async {
    await context.read<StudentRidesController>().refreshActiveRide();
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<StudentRidesController>();
    final ride = controller.activeRide;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Your ride'),
        actions: [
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
    return [
      _StatusBanner(ride: ride),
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
      const SizedBox(height: 20),
      Text(
        'Live map tracking and payment are not part of this prototype phase.',
        textAlign: TextAlign.center,
        style: theme.textTheme.bodySmall
            ?.copyWith(color: theme.colorScheme.outline),
      ),
    ];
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
