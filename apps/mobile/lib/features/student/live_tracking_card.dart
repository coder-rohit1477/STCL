import 'package:flutter/material.dart';

import '../../shared/formatting.dart';
import '../rides/live_track.dart';
import '../rides/models/ride_track.dart';

/// The student's live view of where their driver is.
///
/// Sits under the map and carries the numbers the map cannot show: the ETA,
/// the distance still to go, the driver's coordinates and how many updates have
/// arrived. Every value came from the server, pushed over the live socket or
/// polled from `GET /rides/<id>/track/`; the card never animates a driver
/// forward on its own.
class LiveTrackingCard extends StatelessWidget {
  const LiveTrackingCard({
    required this.track,
    required this.mode,
    required this.lastPolledAt,
    this.onRefresh,
    super.key,
  });

  final RideTrack track;

  /// How the card is being kept current: pushed (live), polled, or not.
  final TrackingMode mode;
  final DateTime? lastPolledAt;
  final VoidCallback? onRefresh;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Card(
      key: const Key('live-tracking-card'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.my_location, size: 18, color: scheme.primary),
                const SizedBox(width: 8),
                Text(
                  track.leg?.label ?? 'Live tracking',
                  key: const Key('tracking-leg-label'),
                  style: theme.textTheme.titleSmall,
                ),
                const Spacer(),
                _LiveDot(mode: mode),
              ],
            ),
            const SizedBox(height: 14),
            if (!track.isTrackable)
              Text(
                'Tracking starts once your driver sets off.',
                key: const Key('tracking-not-started'),
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: scheme.outline,
                ),
              )
            else if (!track.hasLocation)
              Text(
                'Waiting for your driver’s first location update…',
                key: const Key('tracking-awaiting-location'),
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: scheme.outline,
                ),
              )
            else
              ..._locationBody(theme, scheme),
            if (lastPolledAt != null) ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  Text(
                    'Updated ${clockTime(lastPolledAt!)}',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: scheme.outline,
                    ),
                  ),
                  const Spacer(),
                  if (onRefresh != null)
                    TextButton(
                      key: const Key('tracking-refresh-button'),
                      onPressed: onRefresh,
                      child: const Text('Refresh'),
                    ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  List<Widget> _locationBody(ThemeData theme, ColorScheme scheme) {
    final latest = track.latest!;
    return [
      Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'DRIVER POSITION',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: scheme.outline,
                  ),
                ),
                Text(
                  latest.coordinates,
                  key: const Key('driver-coordinates'),
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontFeatures: const [],
                    letterSpacing: 0.2,
                  ),
                ),
              ],
            ),
          ),
          if (track.etaLabel != null)
            Padding(
              padding: const EdgeInsets.only(right: 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(
                    'ETA',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: scheme.outline,
                    ),
                  ),
                  Text(
                    track.etaLabel!,
                    key: const Key('eta-value'),
                    style: theme.textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
            ),
          if (track.distanceRemainingKm != null)
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(
                  'TO GO',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: scheme.outline,
                  ),
                ),
                Text(
                  '${track.distanceRemainingKm} km',
                  key: const Key('distance-remaining'),
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                    color: scheme.primary,
                  ),
                ),
              ],
            ),
        ],
      ),
      const SizedBox(height: 14),
      ClipRRect(
        borderRadius: BorderRadius.circular(999),
        child: LinearProgressIndicator(
          key: const Key('leg-progress-bar'),
          value: track.legProgress,
          minHeight: 8,
          backgroundColor: scheme.surfaceContainerHighest,
        ),
      ),
      const SizedBox(height: 6),
      Row(
        children: [
          Text(
            track.leg == TrackLeg.approach ? 'Heading to you' : 'Pickup',
            style: theme.textTheme.labelSmall?.copyWith(color: scheme.outline),
          ),
          const Spacer(),
          Text(
            track.leg == TrackLeg.approach ? 'Pickup' : 'Destination',
            style: theme.textTheme.labelSmall?.copyWith(color: scheme.outline),
          ),
        ],
      ),
      const SizedBox(height: 12),
      Text(
        '${track.trail.length} '
        '${track.trail.length == 1 ? 'update' : 'updates'} received',
        key: const Key('trail-count'),
        style: theme.textTheme.bodySmall?.copyWith(color: scheme.outline),
      ),
      // Two separate disclosures: a real device ping must not pick up a
      // simulation label just because the ETA is an estimate.
      if (latest.isSimulated)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(
            'Location feed is simulated in this prototype.',
            key: const Key('simulated-notice'),
            style: theme.textTheme.bodySmall?.copyWith(color: scheme.outline),
          ),
        ),
      if (track.etaIsEstimate && track.etaMinutes != null)
        Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Text(
            'ETA is estimated from a fixed average speed, not traffic.',
            key: const Key('eta-basis-notice'),
            style: theme.textTheme.bodySmall?.copyWith(color: scheme.outline),
          ),
        ),
    ];
  }
}

/// Whether updates are pushed (Live), fetched every few seconds (Updating),
/// or stopped (Paused).
class _LiveDot extends StatelessWidget {
  const _LiveDot({required this.mode});

  final TrackingMode mode;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (label, color) = switch (mode) {
      TrackingMode.live => ('Live', scheme.primary),
      TrackingMode.polling => ('Updating', scheme.tertiary),
      TrackingMode.stopped => ('Paused', scheme.outlineVariant),
    };
    return Row(
      key: Key('tracking-mode-${mode.name}'),
      children: [
        Container(
          width: 8,
          height: 8,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: color,
          ),
        ),
        const SizedBox(width: 6),
        Text(
          label,
          style: Theme.of(context).textTheme.labelSmall?.copyWith(
                color: scheme.outline,
              ),
        ),
      ],
    );
  }
}
