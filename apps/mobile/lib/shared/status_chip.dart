import 'package:flutter/material.dart';

import '../core/domain/generated.dart';

/// A coloured pill showing a ride's state.
///
/// Colour is derived from the state's meaning, not from its position in the
/// enum, so adding a state later cannot silently reuse someone else's colour.
class RideStateChip extends StatelessWidget {
  const RideStateChip({required this.state, this.label, super.key});

  final RideState state;
  final String? label;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (background, foreground) = switch (state) {
      RideState.requested => (
          scheme.tertiaryContainer,
          scheme.onTertiaryContainer
        ),
      RideState.accepted ||
      RideState.driverArriving ||
      RideState.inProgress =>
        (scheme.primaryContainer, scheme.onPrimaryContainer),
      RideState.completed => (
          scheme.secondaryContainer,
          scheme.onSecondaryContainer
        ),
      RideState.cancelled => (scheme.errorContainer, scheme.onErrorContainer),
    };

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        label ?? state.label,
        style: Theme.of(context).textTheme.labelMedium?.copyWith(
              color: foreground,
              fontWeight: FontWeight.w600,
            ),
      ),
    );
  }
}
