import 'package:flutter/material.dart';

import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../ratings/models/ride_rating.dart';
import '../ratings/rating_card.dart';
import '../rides/models/ride.dart';

/// A finished ride, opened from history: what happened, and rating the driver.
///
/// The live ride screen only follows the *active* ride, so without this a
/// completed ride could never be reopened, and so never rated. Everything
/// shown comes from the history row already in hand; only the rating is
/// fetched.
class PastRideScreen extends StatelessWidget {
  const PastRideScreen({required this.ride, super.key});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final driver = ride.driver;
    final vehicle = ride.vehicle;
    final finished = ride.completedAt ?? ride.pickupAt;

    return Scaffold(
      appBar: AppBar(title: const Text('Past ride')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
        children: [
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      RideStateChip(state: ride.state, label: ride.stateLabel),
                      const Spacer(),
                      Text(
                        rupees(ride.fareAmount),
                        style: theme.textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  TripRoute(
                    pickup: ride.pickupAddress,
                    destination: ride.dropoffAddress,
                  ),
                  const SizedBox(height: 12),
                  Text(
                    'Finished ${friendlyDateTime(finished.toLocal())}',
                    style: theme.textTheme.bodySmall
                        ?.copyWith(color: theme.colorScheme.outline),
                  ),
                ],
              ),
            ),
          ),
          if (driver != null) ...[
            const SizedBox(height: 12),
            Card(
              margin: EdgeInsets.zero,
              child: ListTile(
                leading: const Icon(Icons.person_outline),
                title: Text(driver.fullName),
                subtitle: vehicle == null ? null : Text(vehicle.describe),
              ),
            ),
          ],
          if (ride.isCompleted && driver != null) ...[
            const SizedBox(height: 12),
            RatingCard(subject: RatingSubject.driverOf(ride)),
          ],
        ],
      ),
    );
  }
}
