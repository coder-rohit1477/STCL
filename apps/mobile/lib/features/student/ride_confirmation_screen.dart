import 'package:flutter/material.dart';

import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../rides/models/ride.dart';
import 'ride_details_screen.dart';

/// Shown immediately after a booking succeeds.
///
/// Confirms what was booked and hands the student straight to the live ride
/// view, where the driver's acceptance will appear.
class RideConfirmationScreen extends StatelessWidget {
  const RideConfirmationScreen({required this.ride, super.key});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Ride requested')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Center(
            child: Column(
              children: [
                Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: scheme.primaryContainer,
                    shape: BoxShape.circle,
                  ),
                  child: Icon(
                    Icons.check_rounded,
                    size: 36,
                    color: scheme.onPrimaryContainer,
                  ),
                ),
                const SizedBox(height: 14),
                Text(
                  ride.isScheduled ? 'Ride scheduled' : 'Looking for a driver',
                  style: theme.textTheme.headlineSmall,
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 6),
                Text(
                  rideStateHint(ride.state),
                  style: theme.textTheme.bodyMedium
                      ?.copyWith(color: scheme.outline),
                  textAlign: TextAlign.center,
                ),
              ],
            ),
          ),
          const SizedBox(height: 28),
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      RideStateChip(state: ride.state, label: ride.stateLabel),
                      Text(
                        ride.rideTypeLabel,
                        style: theme.textTheme.labelLarge
                            ?.copyWith(color: scheme.outline),
                      ),
                    ],
                  ),
                  const SizedBox(height: 18),
                  TripRoute(
                    pickup: ride.pickupAddress,
                    destination: ride.dropoffAddress,
                  ),
                  const Divider(height: 32),
                  _Row(label: 'Pickup', value: friendlyDateTime(ride.pickupAt)),
                  _Row(label: 'Fare', value: rupees(ride.fareAmount)),
                  _Row(label: 'Booking ref', value: ride.id.split('-').first),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          Text(
            'No payment has been taken — this prototype does not process '
            'payments.',
            style: theme.textTheme.bodySmall?.copyWith(color: scheme.outline),
            textAlign: TextAlign.center,
          ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
          child: FilledButton(
            key: const Key('track-ride-button'),
            style: FilledButton.styleFrom(
              minimumSize: const Size.fromHeight(52),
            ),
            onPressed: () {
              Navigator.of(context).pushReplacement(
                MaterialPageRoute(
                  builder: (_) => RideDetailsScreen(rideId: ride.id),
                ),
              );
            },
            child: const Text('Track this ride'),
          ),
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
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text(label,
              style: theme.textTheme.bodyMedium
                  ?.copyWith(color: theme.colorScheme.outline)),
          Text(value, style: theme.textTheme.bodyLarge),
        ],
      ),
    );
  }
}
