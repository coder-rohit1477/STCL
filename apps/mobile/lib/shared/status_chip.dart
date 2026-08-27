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

/// A coloured pill for a driver's or a vehicle's verification state.
///
/// Same rule as [RideStateChip]: the colour comes from what the state means —
/// waiting, cleared, refused — not from where it sits in the enum.
class VerificationChip extends StatelessWidget {
  const VerificationChip({required this.state, this.label, super.key});

  /// The wire value: PENDING, VERIFIED or REJECTED.
  final String state;
  final String? label;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final value = VerificationState.fromWire(state);
    final (background, foreground) = switch (value) {
      VerificationState.pending => (
          scheme.tertiaryContainer,
          scheme.onTertiaryContainer
        ),
      VerificationState.verified => (
          scheme.primaryContainer,
          scheme.onPrimaryContainer
        ),
      VerificationState.rejected => (
          scheme.errorContainer,
          scheme.onErrorContainer
        ),
    };

    return _Pill(
      text: label ?? value.label,
      background: background,
      foreground: foreground,
    );
  }
}

/// A coloured pill for a complaint's state.
class ComplaintStateChip extends StatelessWidget {
  const ComplaintStateChip({required this.state, this.label, super.key});

  /// The wire value: OPEN, IN_REVIEW, RESOLVED or DISMISSED.
  final String state;
  final String? label;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final value = ComplaintState.fromWire(state);
    final (background, foreground) = switch (value) {
      ComplaintState.open => (
          scheme.tertiaryContainer,
          scheme.onTertiaryContainer
        ),
      ComplaintState.inReview => (
          scheme.primaryContainer,
          scheme.onPrimaryContainer
        ),
      ComplaintState.resolved => (
          scheme.secondaryContainer,
          scheme.onSecondaryContainer
        ),
      ComplaintState.dismissed => (
          scheme.surfaceContainerHighest,
          scheme.onSurfaceVariant
        ),
    };

    return _Pill(
      text: label ?? value.label,
      background: background,
      foreground: foreground,
    );
  }
}

/// The shared pill body, so all three chips are the same shape.
class _Pill extends StatelessWidget {
  const _Pill({
    required this.text,
    required this.background,
    required this.foreground,
  });

  final String text;
  final Color background;
  final Color foreground;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        text,
        style: Theme.of(context).textTheme.labelMedium?.copyWith(
              color: foreground,
              fontWeight: FontWeight.w600,
            ),
      ),
    );
  }
}
