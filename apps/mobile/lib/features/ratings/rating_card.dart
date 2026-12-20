import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'models/ride_rating.dart';
import 'rating_screen.dart';
import 'ratings_controller.dart';

/// On a completed ride: the caller's rating of the other side, or the way to
/// leave one. A ride can be rated once, so a rated ride offers no second go.
class RatingCard extends StatefulWidget {
  const RatingCard({required this.subject, super.key});

  final RatingSubject subject;

  @override
  State<RatingCard> createState() => _RatingCardState();
}

class _RatingCardState extends State<RatingCard> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final controller = context.read<RatingsController>();
      if (!controller.isKnown(widget.subject)) {
        controller.load(widget.subject);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<RatingsController>();
    final theme = Theme.of(context);
    final subject = widget.subject;
    final name = subject.name;

    if (!controller.isKnown(subject)) {
      return Card(
        key: const Key('rating-card'),
        margin: EdgeInsets.zero,
        child: ListTile(
          leading: const Icon(Icons.star_outline),
          title: Text('Rate $name'),
          subtitle: Text(controller.busy
              ? 'Checking…'
              : (controller.error ?? 'Checking…')),
          trailing: controller.busy
              ? null
              : TextButton(
                  onPressed: () => controller.load(subject),
                  child: const Text('Retry'),
                ),
        ),
      );
    }

    final rating = controller.ratingFor(subject);
    if (rating != null) {
      return Card(
        key: const Key('rating-card'),
        margin: EdgeInsets.zero,
        child: ListTile(
          leading: Icon(Icons.star_rounded, color: theme.colorScheme.primary),
          title: Text('You rated ${subject.firstName} ${rating.score} of 5',
              key: const Key('my-rating')),
          subtitle: rating.comment.isEmpty
              ? const Text('Thanks for your feedback.')
              : Text('“${rating.comment}”'),
        ),
      );
    }

    return Card(
      key: const Key('rating-card'),
      margin: EdgeInsets.zero,
      child: ListTile(
        key: const Key('open-rating'),
        leading: const Icon(Icons.star_outline),
        title: Text('Rate $name'),
        subtitle: Text(subject.inviteText),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<bool>(
            builder: (_) => RatingScreen(subject: subject),
          ),
        ),
      ),
    );
  }
}
