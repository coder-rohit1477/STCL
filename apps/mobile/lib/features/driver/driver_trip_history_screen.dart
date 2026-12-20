import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../ratings/models/ride_rating.dart';
import '../ratings/rating_hint.dart';
import '../rides/models/ride.dart';
import '../rides/past_ride_screen.dart';
import '../rides/ride_controllers.dart';

/// The driver's finished trips, newest first. Where a driver comes back to
/// rate a passenger they did not rate when the trip ended.
class DriverTripHistoryScreen extends StatefulWidget {
  const DriverTripHistoryScreen({super.key});

  @override
  State<DriverTripHistoryScreen> createState() =>
      _DriverTripHistoryScreenState();
}

class _DriverTripHistoryScreenState extends State<DriverTripHistoryScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<DriverRidesController>().loadTripHistory();
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<DriverRidesController>();
    final trips = controller.tripHistory;

    Widget body;
    if (trips == null) {
      body = controller.error != null && !controller.busy
          ? ListView(children: [
              const SizedBox(height: 40),
              Padding(
                padding: const EdgeInsets.all(16),
                child: ErrorPanel(message: controller.error!),
              ),
            ])
          : const Center(child: CircularProgressIndicator());
    } else if (trips.isEmpty) {
      body = ListView(
        children: const [
          SizedBox(height: 80),
          EmptyState(
            icon: Icons.history,
            title: 'No trips yet',
            description: 'Trips you finish or cancel will be listed here.',
          ),
        ],
      );
    } else {
      body = ListView.separated(
        padding: const EdgeInsets.all(16),
        itemCount: trips.length,
        separatorBuilder: (_, __) => const SizedBox(height: 10),
        itemBuilder: (context, index) {
          final trip = trips[index];
          return DriverTripCard(
            trip: trip,
            onTap: PastRideScreen.rateable(trip, asDriver: true)
                ? () => Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) =>
                            PastRideScreen(ride: trip, asDriver: true),
                      ),
                    )
                : null,
          );
        },
      );
    }

    return Scaffold(
      appBar: AppBar(title: const Text('Trip history')),
      body: RefreshIndicator(
        onRefresh: controller.loadTripHistory,
        child: body,
      ),
    );
  }
}

/// One past trip: state, fare, route, when, the passenger, and whether the
/// driver has rated them.
class DriverTripCard extends StatelessWidget {
  const DriverTripCard({required this.trip, this.onTap, super.key});

  final Ride trip;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final muted =
        theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.outline);
    final student = trip.student;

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
                  RideStateChip(state: trip.state, label: trip.stateLabel),
                  const Spacer(),
                  Text(
                    rupees(trip.fareAmount),
                    style: theme.textTheme.titleMedium
                        ?.copyWith(fontWeight: FontWeight.w700),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              TripRoute(
                pickup: trip.pickupAddress,
                destination: trip.dropoffAddress,
                dense: true,
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Text(friendlyDateTime(trip.pickupAt), style: muted),
                  if (student != null) ...[
                    const SizedBox(width: 12),
                    Icon(Icons.school_outlined,
                        size: 14, color: theme.colorScheme.outline),
                    const SizedBox(width: 4),
                    Expanded(
                      child: Text(student.fullName,
                          overflow: TextOverflow.ellipsis, style: muted),
                    ),
                  ] else
                    const Spacer(),
                  if (PastRideScreen.rateable(trip, asDriver: true))
                    RatingHint(
                      subject: RatingSubject.studentOf(trip),
                      storedScore: trip.myRatingScore,
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
