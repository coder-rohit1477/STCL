import 'package:flutter/material.dart';

import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../ratings/models/ride_rating.dart';
import '../ratings/rating_card.dart';
import 'models/ride.dart';

/// A finished ride, opened from history: what happened, and rating the
/// other side. A student sees the driver and rates them; a driver
/// ([asDriver]) sees the passenger and rates them.
///
/// The live ride screens only follow *active* rides, so without this a
/// completed ride could never be reopened, and so never rated. Everything
/// shown comes from the history row already in hand; only the rating is
/// fetched.
class PastRideScreen extends StatelessWidget {
  const PastRideScreen({required this.ride, this.asDriver = false, super.key});

  final Ride ride;
  final bool asDriver;

  /// Whether this ride can carry the viewer's rating: completed, with
  /// someone on the other side to rate.
  static bool rateable(Ride ride, {bool asDriver = false}) =>
      ride.isCompleted && (asDriver ? ride.student : ride.driver) != null;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final driver = ride.driver;
    final vehicle = ride.vehicle;
    final student = ride.student;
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
          if (!asDriver && driver != null) ...[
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
          if (asDriver && student != null) ...[
            const SizedBox(height: 12),
            Card(
              margin: EdgeInsets.zero,
              child: ListTile(
                leading: const Icon(Icons.school_outlined),
                title: Text(student.fullName),
                subtitle: student.universityId.isEmpty
                    ? null
                    : Text(student.universityId),
              ),
            ),
          ],
          if (rateable(ride, asDriver: asDriver)) ...[
            const SizedBox(height: 12),
            RatingCard(
              subject: asDriver
                  ? RatingSubject.studentOf(ride)
                  : RatingSubject.driverOf(ride),
            ),
          ],
        ],
      ),
    );
  }
}
