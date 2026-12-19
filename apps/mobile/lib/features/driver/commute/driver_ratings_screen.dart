import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../shared/feedback.dart';
import '../../../shared/formatting.dart';
import 'commute_controller.dart';
import 'models/driver_commute.dart';

/// How students rate this driver, broken down by aspect.
///
/// Comments carry no name: the API never says which student wrote one, and
/// the screen says that plainly so a driver does not go looking.
class DriverRatingsScreen extends StatefulWidget {
  const DriverRatingsScreen({super.key});

  @override
  State<DriverRatingsScreen> createState() => _DriverRatingsScreenState();
}

class _DriverRatingsScreenState extends State<DriverRatingsScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<DriverPerformanceController>().refresh();
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<DriverPerformanceController>();
    final performance = controller.performance;

    return Scaffold(
      appBar: AppBar(title: const Text('My ratings')),
      body: RefreshIndicator(
        onRefresh: controller.refresh,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
          children: [
            if (controller.error != null) ...[
              ErrorPanel(
                message: controller.error!,
                onRetry: controller.refresh,
              ),
              const SizedBox(height: 16),
            ],
            if (performance == null && controller.busy)
              const Padding(
                padding: EdgeInsets.all(48),
                child: Center(child: CircularProgressIndicator()),
              )
            else if (performance != null)
              ..._body(context, performance),
          ],
        ),
      ),
    );
  }

  List<Widget> _body(BuildContext context, DriverPerformance performance) {
    final theme = Theme.of(context);
    final summary = performance.summary;
    return [
      _Headline(summary: summary),
      const SizedBox(height: 20),
      Semantics(
        container: true,
        header: true,
        child: Text('By aspect', style: theme.textTheme.titleMedium),
      ),
      const SizedBox(height: 8),
      Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            children: [
              for (final (index, category)
                  in performance.categories.indexed) ...[
                if (index > 0) const SizedBox(height: 14),
                _CategoryBar(category: category),
              ],
            ],
          ),
        ),
      ),
      if (summary.ratingsCount > 0) ...[
        const SizedBox(height: 20),
        Semantics(
          container: true,
          header: true,
          child: Text('Scores given', style: theme.textTheme.titleMedium),
        ),
        const SizedBox(height: 8),
        Card(
          margin: EdgeInsets.zero,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              children: [
                for (final MapEntry(key: score, value: count)
                    in performance.distribution.entries)
                  _DistributionRow(
                    score: score,
                    count: count,
                    total: summary.ratingsCount,
                  ),
              ],
            ),
          ),
        ),
      ],
      const SizedBox(height: 20),
      Semantics(
        container: true,
        header: true,
        child: Text('What students said', style: theme.textTheme.titleMedium),
      ),
      const SizedBox(height: 4),
      Text(
        'Feedback is anonymous. Students are never named here.',
        style: theme.textTheme.bodySmall
            ?.copyWith(color: theme.colorScheme.outline),
      ),
      const SizedBox(height: 8),
      if (performance.comments.isEmpty)
        const EmptyState(
          icon: Icons.chat_bubble_outline,
          title: 'No written feedback yet',
        )
      else
        for (final comment in performance.comments)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Card(
              margin: EdgeInsets.zero,
              child: ListTile(
                title: Text(comment.comment),
                subtitle: Text(friendlyDateTime(comment.createdAt.toLocal())),
                trailing: _Stars(score: comment.score),
              ),
            ),
          ),
    ];
  }
}

class _Headline extends StatelessWidget {
  const _Headline({required this.summary});

  final PerformanceSummary summary;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final rated = summary.averageRating != null;
    final noun = summary.ratingsCount == 1 ? 'rating' : 'ratings';

    return Card(
      key: const Key('ratings-headline'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(
                  rated ? summary.averageRating! : '—',
                  key: const Key('average-rating'),
                  style: theme.textTheme.displaySmall
                      ?.copyWith(fontWeight: FontWeight.w700),
                ),
                const SizedBox(width: 6),
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Icon(Icons.star_rounded, color: scheme.primary),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Text(
                      rated
                          ? 'from ${summary.ratingsCount} $noun'
                          : 'Not rated yet',
                      style: theme.textTheme.bodyMedium
                          ?.copyWith(color: scheme.outline),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: _Stat(
                    label: 'Performance points',
                    value: '${summary.performancePoints}',
                  ),
                ),
                Expanded(
                  child: _Stat(
                    label: 'Completed rides',
                    value: '${summary.completedRides}',
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _Stat extends StatelessWidget {
  const _Stat({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(value, style: theme.textTheme.titleLarge),
        Text(
          label,
          style: theme.textTheme.bodySmall
              ?.copyWith(color: theme.colorScheme.outline),
        ),
      ],
    );
  }
}

class _CategoryBar extends StatelessWidget {
  const _CategoryBar({required this.category});

  final RatingCategory category;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final average = double.tryParse(category.average ?? '');
    return MergeSemantics(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(category.label, style: theme.textTheme.bodyMedium),
              const Spacer(),
              Text(
                category.average ?? 'Not rated yet',
                style: theme.textTheme.bodyMedium
                    ?.copyWith(fontWeight: FontWeight.w600),
              ),
            ],
          ),
          const SizedBox(height: 6),
          // Decorative: the number above is what a screen reader should say.
          ExcludeSemantics(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: LinearProgressIndicator(
                value: average == null ? 0 : (average / 5).clamp(0.0, 1.0),
                minHeight: 6,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _DistributionRow extends StatelessWidget {
  const _DistributionRow({
    required this.score,
    required this.count,
    required this.total,
  });

  final int score;
  final int count;
  final int total;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        children: [
          // An icon, not a "★" glyph: the bundled font has no star, and the
          // browser would fetch one from Google (or draw a box offline).
          SizedBox(
            width: 34,
            child: Row(
              children: [
                Text('$score', style: theme.textTheme.bodySmall),
                Icon(
                  Icons.star_rounded,
                  size: 14,
                  color: theme.colorScheme.outline,
                  semanticLabel: 'stars',
                ),
              ],
            ),
          ),
          Expanded(
            child: ExcludeSemantics(
              child: ClipRRect(
                borderRadius: BorderRadius.circular(4),
                child: LinearProgressIndicator(
                  value: total == 0 ? 0 : count / total,
                  minHeight: 8,
                ),
              ),
            ),
          ),
          SizedBox(
            width: 28,
            child: Text(
              '$count',
              key: Key('score-$score-count'),
              textAlign: TextAlign.end,
              style: theme.textTheme.bodySmall,
            ),
          ),
        ],
      ),
    );
  }
}

class _Stars extends StatelessWidget {
  const _Stars({required this.score});

  final int score;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme.primary;
    return Semantics(
      label: '$score out of 5',
      child: ExcludeSemantics(
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (var i = 1; i <= 5; i++)
              Icon(
                i <= score ? Icons.star_rounded : Icons.star_outline_rounded,
                size: 16,
                color: color,
              ),
          ],
        ),
      ),
    );
  }
}
