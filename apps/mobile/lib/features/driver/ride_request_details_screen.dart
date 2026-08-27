import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/domain/generated.dart';
import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../rides/models/ride.dart';
import '../rides/ride_controllers.dart';
import 'driver_active_ride_screen.dart';

/// One ride request in full, with the Accept action.
///
/// After accepting, the screen shows the ride as returned by the backend — the
/// state shown is the state the database holds, not an optimistic guess.
class RideRequestDetailsScreen extends StatefulWidget {
  const RideRequestDetailsScreen({required this.ride, super.key});

  final Ride ride;

  @override
  State<RideRequestDetailsScreen> createState() =>
      _RideRequestDetailsScreenState();
}

class _RideRequestDetailsScreenState extends State<RideRequestDetailsScreen> {
  late Ride _ride = widget.ride;

  bool get _isOpenRequest => _ride.state == RideState.requested;

  Future<void> _accept() async {
    final controller = context.read<DriverRidesController>();
    final accepted = await controller.accept(_ride.id);
    if (!mounted) return;

    if (accepted == null) {
      showSnack(context, controller.error ?? 'Could not accept that ride.');
      return;
    }
    setState(() => _ride = accepted);
    showSnack(context, 'Ride accepted — the student has been notified.');
    // Hand the driver straight to the lifecycle controls.
    await Navigator.of(context).pushReplacement(
      MaterialPageRoute(
        builder: (_) => DriverActiveRideScreen(ride: accepted),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<DriverRidesController>();
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(
        title: Text(_isOpenRequest ? 'Ride request' : 'Your ride'),
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Row(
            children: [
              RideStateChip(
                key: const Key('request-state-chip'),
                state: _ride.state,
                label: _ride.stateLabel,
              ),
              const Spacer(),
              Text(
                rupees(_ride.fareAmount),
                key: const Key('request-fare'),
                style: theme.textTheme.headlineSmall?.copyWith(
                  fontWeight: FontWeight.w700,
                  color: theme.colorScheme.primary,
                ),
              ),
            ],
          ),
          const SizedBox(height: 20),
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: TripRoute(
                pickup: _ride.pickupAddress,
                destination: _ride.dropoffAddress,
              ),
            ),
          ),
          const SizedBox(height: 12),
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('PASSENGER',
                      style: theme.textTheme.labelSmall
                          ?.copyWith(color: theme.colorScheme.outline)),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      CircleAvatar(
                        radius: 20,
                        backgroundColor: theme.colorScheme.secondaryContainer,
                        child: Text(
                          (_ride.student?.fullName ?? '?').characters.first,
                          style: TextStyle(
                            color: theme.colorScheme.onSecondaryContainer,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              _ride.student?.fullName ?? 'Student',
                              key: const Key('request-student-name'),
                              style: theme.textTheme.titleMedium,
                            ),
                            if ((_ride.student?.universityId ?? '').isNotEmpty)
                              Text(
                                _ride.student!.universityId,
                                style: theme.textTheme.bodySmall,
                              ),
                          ],
                        ),
                      ),
                    ],
                  ),
                  const Divider(height: 28),
                  _Row(
                    icon: _ride.isScheduled ? Icons.event : Icons.bolt,
                    label: _ride.isScheduled ? 'Scheduled pickup' : 'Requested',
                    value: friendlyDateTime(_ride.pickupAt),
                  ),
                  _Row(
                    icon: Icons.category_outlined,
                    label: 'Booking type',
                    value: _ride.rideTypeLabel,
                  ),
                  if (_ride.vehicle != null)
                    _Row(
                      icon: Icons.directions_car,
                      label: 'Your vehicle',
                      value: _ride.vehicle!.registrationNumber,
                    ),
                ],
              ),
            ),
          ),
          if (controller.error != null) ...[
            const SizedBox(height: 16),
            ErrorPanel(
              message: controller.error!,
              onRetry: controller.clearError,
            ),
          ],
          if (!_isOpenRequest) ...[
            const SizedBox(height: 16),
            Container(
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: theme.colorScheme.primaryContainer,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Row(
                children: [
                  Icon(Icons.check_circle,
                      color: theme.colorScheme.onPrimaryContainer),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(
                      'This ride is assigned to you. Head to the pickup point.',
                      style: TextStyle(
                        color: theme.colorScheme.onPrimaryContainer,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
      bottomNavigationBar: _isOpenRequest
          ? SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                child: FilledButton.icon(
                  key: const Key('accept-ride-button'),
                  onPressed: controller.busy ? null : _accept,
                  icon: const Icon(Icons.check),
                  style: FilledButton.styleFrom(
                    minimumSize: const Size.fromHeight(52),
                  ),
                  label: Text(
                    controller.busy ? 'Accepting…' : 'Accept ride',
                  ),
                ),
              ),
            )
          : null,
    );
  }
}

class _Row extends StatelessWidget {
  const _Row({required this.icon, required this.label, required this.value});

  final IconData icon;
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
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
