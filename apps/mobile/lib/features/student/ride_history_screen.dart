import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../rides/models/ride.dart';
import '../ratings/models/ride_rating.dart';
import '../ratings/ratings_controller.dart';
import '../rides/ride_controllers.dart';
import 'past_ride_screen.dart';

/// Every ride this student has booked, newest first.
class RideHistoryScreen extends StatelessWidget {
  const RideHistoryScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<StudentRidesController>();

    return Scaffold(
      appBar: AppBar(title: const Text('Ride history')),
      body: RefreshIndicator(
        onRefresh: controller.refresh,
        child: controller.history.isEmpty && !controller.busy
            ? ListView(
                children: const [
                  SizedBox(height: 80),
                  EmptyState(
                    icon: Icons.history,
                    title: 'No rides yet',
                    description: 'Rides you book will be listed here.',
                  ),
                ],
              )
            : ListView.separated(
                padding: const EdgeInsets.all(16),
                itemCount: controller.history.length,
                separatorBuilder: (_, __) => const SizedBox(height: 10),
                itemBuilder: (context, index) {
                  final ride = controller.history[index];
                  return RideHistoryCard(
                    ride: ride,
                    onTap: opensPastRide(ride)
                        ? () => Navigator.of(context).push(
                              MaterialPageRoute(
                                builder: (_) => PastRideScreen(ride: ride),
                              ),
                            )
                        : null,
                  );
                },
              ),
      ),
    );
  }
}

/// A completed ride with a driver opens [PastRideScreen], where it can be
/// rated. A cancelled ride has nothing more to show, so it does not open.
bool opensPastRide(Ride ride) => ride.isCompleted && ride.driver != null;

/// One row of ride history.
class RideHistoryCard extends StatelessWidget {
  const RideHistoryCard({required this.ride, this.onTap, super.key});

  final Ride ride;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.all(14),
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
                dense: true,
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Icon(
                    ride.isScheduled ? Icons.event : Icons.bolt,
                    size: 14,
                    color: theme.colorScheme.outline,
                  ),
                  const SizedBox(width: 6),
                  Text(
                    friendlyDateTime(ride.pickupAt),
                    style: theme.textTheme.bodySmall
                        ?.copyWith(color: theme.colorScheme.outline),
                  ),
                  if (ride.driver != null) ...[
                    const SizedBox(width: 12),
                    Icon(Icons.person_outline,
                        size: 14, color: theme.colorScheme.outline),
                    const SizedBox(width: 4),
                    Expanded(
                      child: Text(
                        ride.driver!.fullName,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: theme.colorScheme.outline),
                      ),
                    ),
                  ],
                  if (opensPastRide(ride)) _RatingHint(ride: ride),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// "Rate" on a completed ride the student has not rated, or their score on
/// one they have. Costs no request: the history row carries the student's
/// score, and a rating sent since then is already in the controller.
class _RatingHint extends StatelessWidget {
  const _RatingHint({required this.ride});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final sent = context.select<RatingsController, int?>(
      (c) => c.ratingFor(RatingSubject.driverOf(ride))?.score,
    );
    final score = sent ?? ride.myRatingScore;

    if (score != null) {
      return Semantics(
        label: 'You rated this ride $score of 5',
        child: ExcludeSemantics(
          child: Row(
            key: Key('rated-${ride.id}'),
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.star_rounded, size: 16, color: scheme.primary),
              const SizedBox(width: 2),
              Text('$score', style: theme.textTheme.labelMedium),
            ],
          ),
        ),
      );
    }
    return Container(
      key: Key('rate-hint-${ride.id}'),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(
        color: scheme.primaryContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        'Rate',
        style: theme.textTheme.labelMedium
            ?.copyWith(color: scheme.onPrimaryContainer),
      ),
    );
  }
}
