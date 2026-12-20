import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import 'models/ride_rating.dart';
import 'ratings_controller.dart';

/// Rate the other side of a completed ride: a student their driver, or a
/// driver their student.
///
/// The overall score is required; each aspect is optional and stays unrated
/// (null, never zero) unless the rater picks one. Pops `true` once the
/// backend has stored the rating.
class RatingScreen extends StatefulWidget {
  const RatingScreen({required this.subject, super.key});

  final RatingSubject subject;

  @override
  State<RatingScreen> createState() => _RatingScreenState();
}

class _RatingScreenState extends State<RatingScreen> {
  int? _score;
  late final Map<String, int?> _aspects = {
    for (final aspect in widget.subject.aspects) aspect.field: null,
  };
  final _comment = TextEditingController();

  /// Why the last submit failed. Held here, not read from the controller:
  /// the reload that follows a failure would clear the controller's error.
  String? _submitError;

  @override
  void dispose() {
    _comment.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final score = _score;
    if (score == null) return;
    final controller = context.read<RatingsController>();
    final subject = widget.subject;
    final ok = await controller.submit(
      subject,
      RatingDraft(
        score: score,
        punctuality: _aspects['punctuality'],
        behaviour: _aspects['behaviour'],
        safety: _aspects['safety'],
        drivingQuality: _aspects['driving_quality'],
        comment: _comment.text,
      ),
    );
    if (!mounted) return;
    if (ok) {
      Navigator.of(context).pop(true);
      return;
    }
    final reason = controller.error;
    // Rated already, from another device say: learn what is stored. If there
    // is a rating, this form has nothing left to do, so close it and let the
    // ride screen show the rating that counts.
    await controller.load(subject);
    if (!mounted) return;
    if (controller.ratingFor(subject) != null) {
      Navigator.of(context).pop(false);
      return;
    }
    setState(() => _submitError = reason);
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<RatingsController>();
    final theme = Theme.of(context);
    final subject = widget.subject;
    final submitting = controller.submitting;

    return Scaffold(
      appBar: AppBar(title: Text(subject.title)),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
        children: [
          Text('How was your ride with ${subject.name}?',
              style: theme.textTheme.titleMedium),
          const SizedBox(height: 4),
          Text(
            subject.route,
            style: theme.textTheme.bodySmall
                ?.copyWith(color: theme.colorScheme.outline),
          ),
          const SizedBox(height: 16),
          if (_submitError != null && !submitting) ...[
            ErrorPanel(message: _submitError!),
            const SizedBox(height: 16),
          ],
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Semantics(
                    container: true,
                    header: true,
                    child: Text('Overall', style: theme.textTheme.titleSmall),
                  ),
                  const SizedBox(height: 4),
                  StarPicker(
                    key: const Key('overall-stars'),
                    label: 'Overall',
                    value: _score,
                    onChanged: submitting
                        ? null
                        : (value) => setState(() => _score = value),
                  ),
                  if (_score == null)
                    Text(
                      'Required. Tap a star.',
                      style: theme.textTheme.bodySmall
                          ?.copyWith(color: theme.colorScheme.outline),
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          Semantics(
            container: true,
            header: true,
            child:
                Text('Details (optional)', style: theme.textTheme.titleSmall),
          ),
          const SizedBox(height: 4),
          Text(
            'Leave any of these blank and it stays unrated. Tap a chosen star '
            'again to clear it.',
            style: theme.textTheme.bodySmall
                ?.copyWith(color: theme.colorScheme.outline),
          ),
          const SizedBox(height: 8),
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: Column(
                children: [
                  for (final (field: key, :label) in subject.aspects)
                    Row(
                      children: [
                        Expanded(child: Text(label)),
                        StarPicker(
                          key: Key('aspect-$key'),
                          label: label,
                          value: _aspects[key],
                          size: 28,
                          clearable: true,
                          onChanged: submitting
                              ? null
                              : (value) =>
                                  setState(() => _aspects[key] = value),
                        ),
                      ],
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          TextField(
            key: const Key('rating-comment'),
            controller: _comment,
            enabled: !submitting,
            maxLength: RatingDraft.maxCommentLength,
            minLines: 3,
            maxLines: 6,
            decoration: const InputDecoration(
              labelText: 'Comment (optional)',
              border: OutlineInputBorder(),
            ),
          ),
          Text(
            subject.privacyNote,
            style: theme.textTheme.bodySmall
                ?.copyWith(color: theme.colorScheme.outline),
          ),
          const SizedBox(height: 20),
          FilledButton(
            key: const Key('submit-rating'),
            onPressed: (_score == null || submitting) ? null : _submit,
            child: Text(submitting ? 'Sending…' : 'Submit rating'),
          ),
        ],
      ),
    );
  }
}

/// One to five stars. With [clearable], tapping the chosen star again clears
/// the value back to null (unrated).
class StarPicker extends StatelessWidget {
  const StarPicker({
    required this.label,
    required this.value,
    required this.onChanged,
    this.size = 36,
    this.clearable = false,
    super.key,
  });

  final String label;
  final int? value;
  final ValueChanged<int?>? onChanged;
  final double size;
  final bool clearable;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme.primary;
    final current = value ?? 0;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var star = 1; star <= 5; star++)
          IconButton(
            key: Key('$label-star-$star'),
            tooltip: '$label: $star of 5 stars',
            visualDensity: VisualDensity.compact,
            iconSize: size,
            isSelected: star <= current,
            onPressed: onChanged == null
                ? null
                : () => onChanged!(
                      clearable && value == star ? null : star,
                    ),
            icon: Icon(
              star <= current ? Icons.star_rounded : Icons.star_outline_rounded,
              color: color,
            ),
          ),
      ],
    );
  }
}
