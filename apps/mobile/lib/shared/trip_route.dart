import 'package:flutter/material.dart';

/// Pickup → destination shown as a vertical route with a connector.
///
/// This is the visual anchor of every ride card and detail screen: it reads as a
/// journey rather than as two form fields.
class TripRoute extends StatelessWidget {
  const TripRoute({
    required this.pickup,
    required this.destination,
    this.dense = false,
    super.key,
  });

  final String pickup;
  final String destination;
  final bool dense;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final labelStyle =
        dense ? theme.textTheme.bodyMedium : theme.textTheme.titleMedium;
    final captionStyle = theme.textTheme.labelSmall?.copyWith(
      color: scheme.outline,
      letterSpacing: 0.6,
    );

    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: EdgeInsets.only(top: dense ? 5 : 7),
          child: Column(
            children: [
              _Dot(colour: scheme.primary, filled: true),
              Container(
                width: 2,
                height: dense ? 22 : 30,
                margin: const EdgeInsets.symmetric(vertical: 2),
                color: scheme.outlineVariant,
              ),
              _Dot(colour: scheme.tertiary, filled: false),
            ],
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (!dense) Text('PICKUP', style: captionStyle),
              Text(pickup, style: labelStyle),
              SizedBox(height: dense ? 12 : 14),
              if (!dense) Text('DESTINATION', style: captionStyle),
              Text(destination, style: labelStyle),
            ],
          ),
        ),
      ],
    );
  }
}

class _Dot extends StatelessWidget {
  const _Dot({required this.colour, required this.filled});

  final Color colour;
  final bool filled;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 10,
      height: 10,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: filled ? colour : Colors.transparent,
        border: Border.all(color: colour, width: 2),
      ),
    );
  }
}
