import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/domain/generated.dart';
import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../maps/ride_map_view.dart';
import '../ratings/models/ride_rating.dart';
import '../ratings/rating_card.dart';
import '../rides/models/ride.dart';
import '../rides/models/ride_track.dart';
import '../rides/ride_controllers.dart';

/// The driver's view of a ride they are running.
///
/// Exactly one lifecycle action is offered at a time, chosen from the ride's
/// state. The button calls the backend and the screen then renders whatever the
/// backend returned — the driver's phone never advances a ride by itself.
class DriverActiveRideScreen extends StatefulWidget {
  const DriverActiveRideScreen({required this.ride, super.key});

  final Ride ride;

  @override
  State<DriverActiveRideScreen> createState() => _DriverActiveRideScreenState();
}

class _DriverActiveRideScreenState extends State<DriverActiveRideScreen> {
  late Ride _ride = widget.ride;

  /// The driver reads the same `/rides/<id>/track/` feed the student does, so
  /// both sides of a ride are looking at one source of truth. Held directly for
  /// the same reason as on the student screen: `dispose()` cannot read
  /// inherited widgets.
  RideTrackingController? _tracking;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _ride.isTrackable) _tracking?.start(_ride.id);
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _tracking = context.read<RideTrackingController>();
  }

  @override
  void dispose() {
    _tracking?.stop();
    super.dispose();
  }

  Future<void> _run(Future<Ride?> Function() action, String failureNote) async {
    final updated = await action();
    if (!mounted) return;

    if (updated == null) {
      final message =
          context.read<DriverRidesController>().error ?? failureNote;
      showSnack(context, message);
      return;
    }
    setState(() => _ride = updated);
  }

  Future<void> _simulate() async {
    final controller = context.read<DriverRidesController>();
    final ping = await controller.simulateLocation(_ride.id);
    if (!mounted) return;

    if (ping == null) {
      showSnack(context, controller.error ?? 'Could not send a location.');
      return;
    }
    setState(() {});
    // Re-read the feed so the map moves to where the backend now says the
    // driver is, rather than to where this screen assumed it would be.
    await _tracking?.pollOnce();
    if (!mounted) return;
    showSnack(context, 'Location sent: ${ping.latitude}, ${ping.longitude}');
  }

  Future<void> _confirmCancel() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Cancel this ride?'),
        content: const Text(
          'The student will be told you cancelled. Do this only if you cannot '
          'complete the pickup.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Keep ride'),
          ),
          FilledButton(
            key: const Key('confirm-driver-cancel'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Cancel ride'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    await _run(
      () => context
          .read<DriverRidesController>()
          .cancelRide(_ride.id, reason: 'Cancelled by driver'),
      'Could not cancel that ride.',
    );
  }

  /// The single next lifecycle step, derived from the ride's current state.
  ///
  /// `arrived` is offered while the driver is on the approach and has not yet
  /// marked arrival; it is a milestone, not a state change, so `Start trip`
  /// remains available either way.
  ({String label, IconData icon, Future<Ride?> Function() run})? _primaryAction(
    DriverRidesController controller,
  ) {
    switch (_ride.state) {
      case RideState.accepted:
        return (
          label: "I'm on my way",
          icon: Icons.navigation_outlined,
          run: () => controller.markArriving(_ride.id),
        );
      case RideState.driverArriving:
        if (!_ride.hasArrived) {
          return (
            label: "I've arrived",
            icon: Icons.where_to_vote_outlined,
            run: () => controller.markArrived(_ride.id),
          );
        }
        return (
          label: 'Start trip',
          icon: Icons.play_arrow_rounded,
          run: () => controller.startTrip(_ride.id),
        );
      case RideState.inProgress:
        return (
          label: 'Complete trip',
          icon: Icons.flag_outlined,
          run: () => controller.completeTrip(_ride.id),
        );
      case RideState.requested:
      case RideState.completed:
      case RideState.cancelled:
        return null;
    }
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<DriverRidesController>();
    final track = context.watch<RideTrackingController>().track;
    final theme = Theme.of(context);
    final action = _primaryAction(controller);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Active ride'),
        actions: [
          if (_ride.isCancellable)
            IconButton(
              key: const Key('driver-cancel-button'),
              tooltip: 'Cancel ride',
              onPressed: controller.busy ? null : _confirmCancel,
              icon: const Icon(Icons.cancel_outlined),
            ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Row(
            children: [
              RideStateChip(
                key: const Key('driver-ride-state'),
                state: _ride.state,
                label:
                    _ride.hasArrived ? 'Waiting at pickup' : _ride.stateLabel,
              ),
              const Spacer(),
              Text(
                rupees(_ride.fareAmount),
                style: theme.textTheme.titleLarge?.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
          const SizedBox(height: 18),

          // Errors sit with the controls that caused them, not scrolled away.
          if (controller.error != null) ...[
            ErrorPanel(
              message: controller.error!,
              onRetry: controller.clearError,
            ),
            const SizedBox(height: 12),
          ],

          if (track != null) ...[
            RideMapView(
              map: track.map,
              pickupLabel: _ride.pickupAddress,
              dropoffLabel: _ride.dropoffAddress,
            ),
            const SizedBox(height: 12),
          ],

          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: TripRoute(
                pickup: _ride.pickupAddress,
                destination: _ride.dropoffAddress,
              ),
            ),
          ),

          // The location feed is the driver's live control while under way, so
          // it sits above the reference information below.
          if (_ride.isTrackable) ...[
            const SizedBox(height: 12),
            _LocationFeedCard(
              lastPing: controller.lastPing,
              busy: controller.busy,
              onSend: _simulate,
            ),
          ],

          if (_ride.isTerminal) ...[
            const SizedBox(height: 12),
            _TerminalNotice(ride: _ride),
          ],

          // Rating goes both ways: the driver says how the passenger was.
          if (_ride.isCompleted && _ride.student != null) ...[
            const SizedBox(height: 12),
            RatingCard(subject: RatingSubject.studentOf(_ride)),
          ],

          const SizedBox(height: 12),
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'PASSENGER',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: theme.colorScheme.outline,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    _ride.student?.fullName ?? 'Student',
                    style: theme.textTheme.titleMedium,
                  ),
                  if ((_ride.student?.universityId ?? '').isNotEmpty)
                    Text(
                      _ride.student!.universityId,
                      style: theme.textTheme.bodySmall,
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          _LifecycleTimeline(ride: _ride),
          const SizedBox(height: 20),
          Text(
            'Turn-by-turn navigation is not part of this prototype phase.',
            textAlign: TextAlign.center,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.outline,
            ),
          ),
        ],
      ),
      bottomNavigationBar: action == null
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                child: FilledButton.icon(
                  key: const Key('lifecycle-action-button'),
                  onPressed: controller.busy
                      ? null
                      : () => _run(action.run, 'Could not update the ride.'),
                  icon: Icon(action.icon),
                  style: FilledButton.styleFrom(
                    minimumSize: const Size.fromHeight(52),
                  ),
                  label: Text(controller.busy ? 'Working…' : action.label),
                ),
              ),
            ),
    );
  }
}

/// Timestamps for the steps already completed, straight from the backend.
class _LifecycleTimeline extends StatelessWidget {
  const _LifecycleTimeline({required this.ride});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final steps = <(String, DateTime?)>[
      ('Accepted', ride.acceptedAt),
      ('On the way', ride.arrivingAt),
      ('Arrived at pickup', ride.arrivedAt),
      ('Trip started', ride.startedAt),
      ('Completed', ride.completedAt),
      if (ride.cancelledAt != null) ('Cancelled', ride.cancelledAt),
    ];

    return Card(
      key: const Key('lifecycle-timeline'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'PROGRESS',
              style: theme.textTheme.labelSmall?.copyWith(
                color: theme.colorScheme.outline,
              ),
            ),
            const SizedBox(height: 10),
            for (final (label, at) in steps)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Row(
                  children: [
                    Icon(
                      at == null
                          ? Icons.radio_button_unchecked
                          : Icons.check_circle,
                      size: 16,
                      color: at == null
                          ? theme.colorScheme.outlineVariant
                          : theme.colorScheme.primary,
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        label,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: at == null ? theme.colorScheme.outline : null,
                        ),
                      ),
                    ),
                    Text(
                      at == null ? '—' : clockTime(at),
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.outline,
                        fontFeatures: const [],
                      ),
                    ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// The controlled simulated-location control.
///
/// Labelled as a simulation on purpose: this prototype has no real GPS, and the
/// screen should not imply otherwise. Each press asks the *server* for the next
/// point and persists it.
class _LocationFeedCard extends StatelessWidget {
  const _LocationFeedCard({
    required this.lastPing,
    required this.busy,
    required this.onSend,
  });

  final LocationPing? lastPing;
  final bool busy;
  final VoidCallback onSend;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      key: const Key('location-feed-card'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  Icons.my_location,
                  size: 18,
                  color: theme.colorScheme.primary,
                ),
                const SizedBox(width: 8),
                Text('Location feed', style: theme.textTheme.titleSmall),
                const Spacer(),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 2,
                  ),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.tertiaryContainer,
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: Text(
                    'SIMULATED',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: theme.colorScheme.onTertiaryContainer,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              lastPing == null
                  ? 'No location sent yet. Each step is calculated and stored '
                      'by the server.'
                  : 'Last sent: ${lastPing!.coordinates}',
              key: const Key('last-ping-text'),
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.outline,
              ),
            ),
            const SizedBox(height: 10),
            OutlinedButton.icon(
              key: const Key('send-location-button'),
              onPressed: busy ? null : onSend,
              icon: const Icon(Icons.send, size: 18),
              label: const Text('Send next location'),
            ),
          ],
        ),
      ),
    );
  }
}

class _TerminalNotice extends StatelessWidget {
  const _TerminalNotice({required this.ride});

  final Ride ride;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final cancelled = ride.isCancelled;
    final scheme = theme.colorScheme;

    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: cancelled ? scheme.errorContainer : scheme.primaryContainer,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          Icon(
            cancelled ? Icons.cancel : Icons.check_circle,
            color:
                cancelled ? scheme.onErrorContainer : scheme.onPrimaryContainer,
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              cancelled
                  ? 'This ride was cancelled.'
                  : 'Ride complete. No payment is collected in this prototype.',
              style: TextStyle(
                color: cancelled
                    ? scheme.onErrorContainer
                    : scheme.onPrimaryContainer,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
