import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'models/ride_rating.dart';
import 'ratings_controller.dart';

/// "Rate" on a completed ride the viewer has not rated, or the score they
/// gave. Costs no request: the history row carries the viewer's own score
/// ([storedScore]), and a rating sent since then is already in the
/// controller, so the row updates without reloading the list.
class RatingHint extends StatelessWidget {
  const RatingHint({
    required this.subject,
    required this.storedScore,
    super.key,
  });

  final RatingSubject subject;
  final int? storedScore;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final sent = context.select<RatingsController, int?>(
      (c) => c.ratingFor(subject)?.score,
    );
    final score = sent ?? storedScore;

    if (score != null) {
      return Semantics(
        label: 'You rated this ride $score of 5',
        child: ExcludeSemantics(
          child: Row(
            key: Key('rated-${subject.rideId}'),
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
      key: Key('rate-hint-${subject.rideId}'),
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
