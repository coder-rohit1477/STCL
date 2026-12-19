import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../shared/feedback.dart';
import 'commute_controller.dart';
import 'driver_ratings_screen.dart';
import 'models/driver_commute.dart';

/// The driver's cab and morning run: which students, in which order, how far.
///
/// Everything here is read-only. Cab assignment and the pickup order are an
/// administrator's decisions, so the screen says so instead of offering a
/// control that could not work.
class DriverCommuteScreen extends StatefulWidget {
  const DriverCommuteScreen({super.key});

  @override
  State<DriverCommuteScreen> createState() => _DriverCommuteScreenState();
}

class _DriverCommuteScreenState extends State<DriverCommuteScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<DriverCommuteController>().refresh();
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<DriverCommuteController>();
    final dashboard = controller.dashboard;
    final route = controller.route;

    return Scaffold(
      appBar: AppBar(title: const Text('My commute')),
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
            if (!controller.hasCommute && controller.busy)
              const Padding(
                padding: EdgeInsets.all(48),
                child: Center(child: CircularProgressIndicator()),
              )
            else if (dashboard != null && dashboard.cab == null)
              const EmptyState(
                key: Key('no-cab'),
                icon: Icons.directions_bus_outlined,
                title: 'No cab assigned yet',
                description: 'An administrator assigns each driver a cab and a '
                    'pickup area. Your students and morning run will appear '
                    'here once that happens.',
              )
            else if (dashboard != null && route != null) ...[
              _CabCard(cab: dashboard.cab!),
              const SizedBox(height: 20),
              _RouteSection(route: route),
            ],
            if (dashboard != null) ...[
              const SizedBox(height: 20),
              Card(
                margin: EdgeInsets.zero,
                child: ListTile(
                  key: const Key('open-ratings-tile'),
                  leading: const Icon(Icons.star_outline),
                  title: const Text('My ratings'),
                  subtitle: Text(_ratingLine(dashboard.summary)),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => Navigator.of(context).push(
                    MaterialPageRoute(
                      builder: (_) => const DriverRatingsScreen(),
                    ),
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

String _ratingLine(PerformanceSummary summary) {
  if (summary.averageRating == null) return 'Not rated yet';
  final noun = summary.ratingsCount == 1 ? 'rating' : 'ratings';
  return '${summary.averageRating} average from ${summary.ratingsCount} $noun';
}

class _CabCard extends StatelessWidget {
  const _CabCard({required this.cab});

  final CommuteCab cab;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final fill = cab.seatCapacity == 0
        ? 0.0
        : (cab.occupiedSeats / cab.seatCapacity).clamp(0.0, 1.0);

    return Card(
      key: const Key('cab-card'),
      margin: EdgeInsets.zero,
      semanticContainer: false,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.directions_bus, color: scheme.primary),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(cab.label, style: theme.textTheme.titleLarge),
                ),
                Text(
                  cab.registrationNumber,
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontFamily: 'monospace',
                    fontFamilyFallback: const ['Consolas', 'Courier New'],
                  ),
                ),
              ],
            ),
            if (cab.vehicle.isNotEmpty) ...[
              const SizedBox(height: 4),
              Text(
                cab.vehicle,
                style:
                    theme.textTheme.bodyMedium?.copyWith(color: scheme.outline),
              ),
            ],
            const SizedBox(height: 14),
            _Fact(
              icon: Icons.place_outlined,
              label: 'Pickup area',
              value: cab.areaName,
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Text('Seats', style: theme.textTheme.bodyMedium),
                const Spacer(),
                Text(
                  '${cab.occupiedSeats} / ${cab.seatCapacity} filled',
                  key: const Key('seats-filled'),
                  style: theme.textTheme.bodyMedium
                      ?.copyWith(fontWeight: FontWeight.w600),
                ),
              ],
            ),
            const SizedBox(height: 6),
            // Decorative: "8 / 8 filled" above already says it in words. Left
            // in the semantics tree, the bar swallows the whole card and a
            // screen reader announces the cab as one "progress bar".
            ExcludeSemantics(
              child: ClipRRect(
                borderRadius: BorderRadius.circular(4),
                child: LinearProgressIndicator(value: fill, minHeight: 6),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Fact extends StatelessWidget {
  const _Fact({required this.icon, required this.label, required this.value});

  final IconData icon;
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Row(
      children: [
        Icon(icon, size: 18, color: theme.colorScheme.outline),
        const SizedBox(width: 8),
        Text(label, style: theme.textTheme.bodyMedium),
        const Spacer(),
        Flexible(
          child: Text(
            value,
            textAlign: TextAlign.end,
            style: theme.textTheme.bodyMedium
                ?.copyWith(fontWeight: FontWeight.w600),
          ),
        ),
      ],
    );
  }
}

class _RouteSection extends StatelessWidget {
  const _RouteSection({required this.route});

  final CommuteRoute route;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Expanded(
              child: Semantics(
                container: true,
                header: true,
                child: Text(
                  'Morning run',
                  style: theme.textTheme.titleMedium,
                ),
              ),
            ),
            if (route.totalKm != null)
              Text(
                '${route.totalKm} km of pickups',
                key: const Key('route-total'),
                style: theme.textTheme.bodyMedium
                    ?.copyWith(color: theme.colorScheme.outline),
              ),
          ],
        ),
        const SizedBox(height: 4),
        Text(
          'Collect students in this order. The order is set when the '
          'administrator plans the cab.',
          style: theme.textTheme.bodySmall
              ?.copyWith(color: theme.colorScheme.outline),
        ),
        const SizedBox(height: 10),
        if (route.stops.isEmpty)
          const EmptyState(
            icon: Icons.person_off_outlined,
            title: 'No students on this cab yet',
          )
        else
          Card(
            margin: EdgeInsets.zero,
            child: Column(
              children: [
                for (final (index, stop) in route.stops.indexed) ...[
                  if (index > 0) const Divider(height: 1),
                  _StopTile(stop: stop, isFirst: index == 0),
                ],
              ],
            ),
          ),
      ],
    );
  }
}

class _StopTile extends StatelessWidget {
  const _StopTile({required this.stop, required this.isFirst});

  final CommuteStop stop;
  final bool isFirst;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final details = [
      if (stop.universityId.isNotEmpty) stop.universityId,
      stop.pickupAddress,
    ].join(' · ');

    // Its own semantics node, so a screen reader reads one stop at a time
    // instead of the whole run as a single block.
    return MergeSemantics(
      child: ListTile(
        key: Key('stop-${stop.sequence}'),
        leading: CircleAvatar(
          radius: 16,
          backgroundColor: scheme.primaryContainer,
          foregroundColor: scheme.onPrimaryContainer,
          child: Text(
            '${stop.sequence}',
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
        ),
        title: Text(stop.fullName),
        subtitle: Text(details),
        trailing: Text(
          isFirst ? 'First pickup' : '+${stop.legDistanceKm} km',
          style: theme.textTheme.bodySmall?.copyWith(color: scheme.outline),
        ),
      ),
    );
  }
}
