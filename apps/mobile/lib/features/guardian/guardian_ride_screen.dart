import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../maps/ride_map_view.dart';
import '../rides/live_track.dart';
import '../rides/models/ride.dart';
import '../student/live_tracking_card.dart';
import 'guardian_controller.dart';

/// One student's ride, watched by their guardian.
///
/// State and location come from the server: pushed over the live socket while
/// it is open, polled from `GET /rides/<id>/track/` when it is not (see
/// [TrackingScheduler]). If the student has turned live location off, the
/// screen says so plainly instead of pretending there is nothing to show.
class GuardianRideScreen extends StatefulWidget {
  const GuardianRideScreen({required this.ride, super.key});

  final Ride ride;

  @override
  State<GuardianRideScreen> createState() => _GuardianRideScreenState();
}

class _GuardianRideScreenState extends State<GuardianRideScreen> {
  static const _interval = Duration(seconds: 5);

  GuardianController? _controller;
  TrackingScheduler? _scheduler;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final controller = _controller!;
      _scheduler = TrackingScheduler(
        poll: (rideId) async {
          await controller.loadTrack(rideId);
          return controller.track;
        },
        onTrack: controller.applyTrack,
        onRefused: (code, detail) {
          if (code == LiveClosed.forbidden) {
            controller.denyTrack(detail ?? 'Live location is turned off.');
          }
        },
        onChange: () {
          if (mounted) setState(() {});
        },
        live: context.read<LiveTrackSource?>(),
        fastInterval: _interval,
      )..start(widget.ride.id);
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Held directly: `dispose()` cannot look up an inherited widget.
    _controller = context.read<GuardianController>();
  }

  @override
  void dispose() {
    _scheduler?.dispose();
    _controller?.clearTrack();
    super.dispose();
  }

  Future<void> _poll() async {
    await _scheduler?.pollNow();
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<GuardianController>();
    final ride = widget.ride;
    final theme = Theme.of(context);
    final track = controller.track;

    return Scaffold(
      appBar: AppBar(
        title: Text(ride.student?.fullName ?? 'Ride'),
        actions: [
          IconButton(
            key: const Key('guardian-refresh'),
            tooltip: 'Refresh',
            onPressed: controller.busy ? null : _poll,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _poll,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Row(
              children: [
                RideStateChip(
                  key: const Key('guardian-ride-state'),
                  state: track?.state ?? ride.state,
                  label: track?.stateLabel ?? ride.stateLabel,
                ),
                const Spacer(),
                Text(
                  rupees(ride.fareAmount),
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            // Same tracking source as the student's screen, same map widget.
            if (track != null) ...[
              RideMapView(
                map: track.map,
                pickupLabel: ride.pickupAddress,
                dropoffLabel: ride.dropoffAddress,
              ),
              const SizedBox(height: 12),
            ],
            if (controller.trackDenied != null) ...[
              _LocationDenied(message: controller.trackDenied!),
              const SizedBox(height: 12),
            ] else if (track != null) ...[
              LiveTrackingCard(
                track: track,
                mode: _scheduler?.mode ?? TrackingMode.stopped,
                lastPolledAt: _scheduler?.lastUpdatedAt,
                onRefresh: controller.busy ? null : _poll,
              ),
              const SizedBox(height: 12),
            ],
            Card(
              margin: EdgeInsets.zero,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: TripRoute(
                  pickup: ride.pickupAddress,
                  destination: ride.dropoffAddress,
                ),
              ),
            ),
            const SizedBox(height: 12),
            if (ride.driver != null)
              Card(
                key: const Key('guardian-driver-card'),
                margin: EdgeInsets.zero,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'DRIVER',
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: theme.colorScheme.outline,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        ride.driver!.fullName,
                        style: theme.textTheme.titleMedium,
                      ),
                      Text(
                        ride.driver!.phone,
                        style: theme.textTheme.bodySmall,
                      ),
                      if (ride.vehicle != null) ...[
                        const Divider(height: 24),
                        Text(
                          ride.vehicle!.describe,
                          style: theme.textTheme.bodyLarge,
                        ),
                        Text(
                          ride.vehicle!.registrationNumber,
                          style: theme.textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w700,
                            letterSpacing: 1.1,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            if (controller.error != null && controller.trackDenied == null) ...[
              const SizedBox(height: 12),
              ErrorPanel(message: controller.error!, onRetry: _poll),
            ],
            const SizedBox(height: 20),
            Text(
              'You are watching this ride read-only. Only the student or their '
              'driver can change it.',
              textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.outline,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The student turned live location off for this guardian.
class _LocationDenied extends StatelessWidget {
  const _LocationDenied({required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Container(
      key: const Key('guardian-location-denied'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        children: [
          Icon(Icons.location_off_outlined, color: scheme.outline),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Live location is off', style: theme.textTheme.titleSmall),
                const SizedBox(height: 2),
                Text(
                  message,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.outline,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
