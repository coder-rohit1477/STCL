import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../rides/models/ride.dart';
import 'rate_driver_screen.dart';
import 'ratings_controller.dart';

/// On a completed ride: the student's rating of the driver, or the way to
/// leave one. A ride can be rated once, so a rated ride offers no second go.
class RateDriverCard extends StatefulWidget {
  const RateDriverCard({required this.ride, super.key});

  final Ride ride;

  @override
  State<RateDriverCard> createState() => _RateDriverCardState();
}

class _RateDriverCardState extends State<RateDriverCard> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final controller = context.read<RatingsController>();
      if (!controller.isKnown(widget.ride.id)) controller.load(widget.ride.id);
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<RatingsController>();
    final theme = Theme.of(context);
    final rideId = widget.ride.id;
    final driver = widget.ride.driver?.fullName ?? 'your driver';
    final firstName = driver.split(' ').first;

    if (!controller.isKnown(rideId)) {
      return Card(
        key: const Key('rate-driver-card'),
        margin: EdgeInsets.zero,
        child: ListTile(
          leading: const Icon(Icons.star_outline),
          title: Text('Rate $driver'),
          subtitle: Text(controller.busy
              ? 'Checking…'
              : (controller.error ?? 'Checking…')),
          trailing: controller.busy
              ? null
              : TextButton(
                  onPressed: () => controller.load(rideId),
                  child: const Text('Retry'),
                ),
        ),
      );
    }

    final rating = controller.ratingFor(rideId);
    if (rating != null) {
      return Card(
        key: const Key('rate-driver-card'),
        margin: EdgeInsets.zero,
        child: ListTile(
          leading: Icon(Icons.star_rounded, color: theme.colorScheme.primary),
          title: Text('You rated $firstName ${rating.score} of 5',
              key: const Key('my-rating')),
          subtitle: rating.comment.isEmpty
              ? const Text('Thanks for your feedback.')
              : Text('“${rating.comment}”'),
        ),
      );
    }

    return Card(
      key: const Key('rate-driver-card'),
      margin: EdgeInsets.zero,
      child: ListTile(
        key: const Key('open-rate-driver'),
        leading: const Icon(Icons.star_outline),
        title: Text('Rate $driver'),
        subtitle: const Text('Your score and comment help other students'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<bool>(
            builder: (_) => RateDriverScreen(ride: widget.ride),
          ),
        ),
      ),
    );
  }
}
