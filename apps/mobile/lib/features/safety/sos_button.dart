import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../rides/models/ride.dart';
import '../rides/models/ride_track.dart';
import 'models/sos.dart';
import 'sos_controller.dart';

/// The SOS button, per the SRS: prominent, on the active-ride screen, and only
/// one confirmation tap away.
///
/// Pressing it calls the backend, which records the alert and fans out to
/// emergency contacts, guardians and admins. Nothing about the alert exists
/// until the server says so, and the ride is not affected.
class SosButton extends StatelessWidget {
  const SosButton({required this.ride, this.track, super.key});

  final Ride ride;

  /// The latest tracking snapshot, if the screen has one — its coordinates are
  /// the best position available in a phase with no device GPS.
  final RideTrack? track;

  /// Where to say the student is. Falls back to the pickup point.
  (String latitude, String longitude) get _position {
    final latest = track?.latest;
    if (latest != null) return (latest.latitude, latest.longitude);
    return (ride.pickupLatitude, ride.pickupLongitude);
  }

  Future<void> _confirmAndRaise(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        icon: Icon(
          Icons.warning_amber_rounded,
          color: Theme.of(dialogContext).colorScheme.error,
          size: 32,
        ),
        title: const Text('Send an emergency alert?'),
        content: const Text(
          'Your emergency contacts, your guardians and STCL administrators will '
          'be alerted with your location and ride details.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            key: const Key('confirm-sos'),
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(dialogContext).colorScheme.error,
              foregroundColor: Theme.of(dialogContext).colorScheme.onError,
            ),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Send alert'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) return;

    final controller = context.read<SosController>();
    final (latitude, longitude) = _position;
    final event = await controller.raise(
      latitude: latitude,
      longitude: longitude,
    );
    if (!context.mounted) return;

    if (event == null) {
      showSnack(context, controller.error ?? 'Could not send the alert.');
      return;
    }
    await showDialog<void>(
      context: context,
      builder: (_) => _SosSentDialog(event: event),
    );
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<SosController>();
    final scheme = Theme.of(context).colorScheme;
    final open = controller.openAlert;

    if (open != null) return _OpenAlertCard(event: open);

    return SizedBox(
      width: double.infinity,
      child: FilledButton.icon(
        key: const Key('sos-button'),
        onPressed: controller.busy ? null : () => _confirmAndRaise(context),
        icon: const Icon(Icons.sos_rounded),
        style: FilledButton.styleFrom(
          backgroundColor: scheme.error,
          foregroundColor: scheme.onError,
          minimumSize: const Size.fromHeight(54),
          textStyle: Theme.of(context).textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w700,
                letterSpacing: 0.5,
              ),
        ),
        label: Text(controller.busy ? 'Sending…' : 'EMERGENCY SOS'),
      ),
    );
  }
}

/// Shown while the student has an alert still open.
class _OpenAlertCard extends StatelessWidget {
  const _OpenAlertCard({required this.event});

  final SosEvent event;

  Future<void> _standDown(BuildContext context) async {
    final controller = context.read<SosController>();
    final ok =
        await controller.resolve(event.id, note: 'Stood down by student');
    if (!context.mounted) return;
    showSnack(
      context,
      ok
          ? 'Alert stood down.'
          : controller.error ?? 'Could not update the alert.',
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final controller = context.watch<SosController>();

    return Container(
      key: const Key('open-sos-card'),
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: scheme.errorContainer,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.sos_rounded, color: scheme.onErrorContainer),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'Emergency alert ${event.stateLabel.toLowerCase()}',
                  style: theme.textTheme.titleMedium?.copyWith(
                    color: scheme.onErrorContainer,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            event.acknowledgedByName != null
                ? '${event.acknowledgedByName} has seen your alert.'
                : 'Your contacts and STCL admins have been alerted.',
            style: TextStyle(color: scheme.onErrorContainer),
          ),
          const SizedBox(height: 12),
          OutlinedButton(
            key: const Key('stand-down-sos'),
            onPressed: controller.busy ? null : () => _standDown(context),
            style: OutlinedButton.styleFrom(
              foregroundColor: scheme.onErrorContainer,
              side: BorderSide(color: scheme.onErrorContainer),
            ),
            child: const Text("I'm safe — stand down"),
          ),
        ],
      ),
    );
  }
}

/// Confirms what the backend actually recorded, including who was alerted.
class _SosSentDialog extends StatelessWidget {
  const _SosSentDialog({required this.event});

  final SosEvent event;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return AlertDialog(
      key: const Key('sos-sent-dialog'),
      icon: Icon(Icons.check_circle, color: theme.colorScheme.error, size: 32),
      title: const Text('Alert sent'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Recorded at ${event.coordinates}.'),
          const SizedBox(height: 12),
          if (event.alerts.isEmpty)
            Text(
              'No emergency contacts, guardians or admins are set up yet, so '
              'nobody could be alerted. The alert itself is recorded.',
              style: theme.textTheme.bodySmall,
            )
          else ...[
            Text('Alerted', style: theme.textTheme.labelLarge),
            const SizedBox(height: 4),
            for (final alert in event.alerts)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Text(
                  '· ${alert.recipientName} (${alert.describeKind})',
                  style: theme.textTheme.bodySmall,
                ),
              ),
            const SizedBox(height: 10),
            Text(
              'No SMS or call is actually placed in this prototype — the alert '
              'and its recipients are recorded in the database.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.outline,
              ),
            ),
          ],
        ],
      ),
      actions: [
        FilledButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Done'),
        ),
      ],
    );
  }
}
