import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../auth/session.dart';
import '../rides/models/ride.dart';
import '../rides/ride_controllers.dart';
import '../verification/driver_documents_screen.dart';
import '../verification/verification_controller.dart';
import 'commute/driver_commute_screen.dart';
import 'commute/driver_ratings_screen.dart';
import 'driver_active_ride_screen.dart';
import 'driver_trip_history_screen.dart';
import 'ride_request_details_screen.dart';
import 'ride_requests_screen.dart';

/// Driver dashboard: availability, then work.
///
/// The online/offline switch is the first control because nothing else matters
/// until the driver is online — and an unverified driver is told why they
/// cannot be.
class DriverHome extends StatefulWidget {
  const DriverHome({super.key});

  @override
  State<DriverHome> createState() => _DriverHomeState();
}

class _DriverHomeState extends State<DriverHome> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<DriverRidesController>().refresh();
      // Verification is what gates every other control on this screen, so it is
      // loaded with the rest rather than only when the driver goes looking.
      context.read<VerificationController>().refresh();
    });
  }

  Future<void> _refresh() async {
    await context.read<DriverRidesController>().refresh();
    if (!mounted) return;
    await context.read<VerificationController>().refresh();
  }

  void _open(Widget screen) {
    Navigator.of(context)
        .push(MaterialPageRoute(builder: (_) => screen))
        .then((_) {
      if (mounted) _refresh();
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<DriverRidesController>();
    final verification = context.watch<VerificationController>();
    final name = context.watch<Session>().fullName ?? 'Driver';
    final availability = controller.availability;
    final profile = verification.profile;

    return RefreshIndicator(
      onRefresh: _refresh,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
        children: [
          Text(name, style: Theme.of(context).textTheme.headlineSmall),
          const SizedBox(height: 2),
          Text(
            availability == null
                ? 'Checking your status…'
                : 'Verification: ${availability.verificationState}',
            style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                  color: Theme.of(context).colorScheme.outline,
                ),
          ),
          const SizedBox(height: 18),

          if (controller.error != null) ...[
            ErrorPanel(message: controller.error!, onRetry: _refresh),
            const SizedBox(height: 16),
          ],

          // Verification comes before availability: until an administrator has
          // approved these documents, the switch below cannot be turned on.
          if (profile != null && !profile.isVerified) ...[
            _VerificationCard(
              onOpen: () => _open(const DriverDocumentsScreen()),
            ),
            const SizedBox(height: 16),
          ],

          const _AvailabilityCard(),
          const SizedBox(height: 12),
          // The daily commute cab is a driver's regular work, apart from the
          // one-off ride requests below, so it gets its own entry.
          Card(
            margin: EdgeInsets.zero,
            child: Column(
              children: [
                ListTile(
                  key: const Key('open-commute-tile'),
                  leading: const Icon(Icons.directions_bus_outlined),
                  title: const Text('My commute'),
                  subtitle: const Text('Your cab, students and morning run'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _open(const DriverCommuteScreen()),
                ),
                const Divider(height: 1),
                ListTile(
                  key: const Key('open-ratings-home-tile'),
                  leading: const Icon(Icons.star_outline),
                  title: const Text('My ratings'),
                  subtitle: const Text('How students rate your rides'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _open(const DriverRatingsScreen()),
                ),
                const Divider(height: 1),
                ListTile(
                  key: const Key('open-trip-history-tile'),
                  leading: const Icon(Icons.history),
                  title: const Text('Trip history'),
                  subtitle: const Text('Past trips, and passengers to rate'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _open(const DriverTripHistoryScreen()),
                ),
              ],
            ),
          ),
          const SizedBox(height: 20),

          // Active work first — a driver mid-ride should not hunt for it.
          if (controller.activeRides.isNotEmpty) ...[
            Text('Active ride', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            for (final ride in controller.activeRides)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: _DriverRideCard(
                  ride: ride,
                  onTap: () => _open(DriverActiveRideScreen(ride: ride)),
                ),
              ),
            const SizedBox(height: 16),
          ],

          Row(
            children: [
              Text('Ride requests',
                  style: Theme.of(context).textTheme.titleMedium),
              const Spacer(),
              if (controller.requests.isNotEmpty)
                TextButton(
                  key: const Key('see-all-requests'),
                  onPressed: () => _open(const RideRequestsScreen()),
                  child: Text('See all (${controller.requests.length})'),
                ),
            ],
          ),
          const SizedBox(height: 8),
          if (!controller.canAcceptRides)
            EmptyState(
              icon: controller.isVerified
                  ? Icons.toggle_off_outlined
                  : Icons.pending_outlined,
              title: controller.isVerified
                  ? 'You are offline'
                  : 'Awaiting verification',
              description: controller.isVerified
                  ? 'Go online to start receiving ride requests.'
                  : 'An administrator must verify your documents before you '
                      'can go online.',
            )
          else if (controller.requests.isEmpty)
            const EmptyState(
              icon: Icons.inbox_outlined,
              title: 'No open requests',
              description: 'New student requests will appear here.',
            )
          else
            for (final ride in controller.requests.take(3))
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: _DriverRideCard(
                  ride: ride,
                  onTap: () => _open(RideRequestDetailsScreen(ride: ride)),
                ),
              ),

          const SizedBox(height: 20),
          Card(
            margin: EdgeInsets.zero,
            child: ListTile(
              key: const Key('open-documents-tile'),
              leading: const Icon(Icons.badge_outlined),
              title: const Text('Documents and vehicle'),
              subtitle: Text(
                profile == null
                    ? 'Licence, ID and vehicle registration'
                    : profile.verificationStateLabel,
              ),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _open(const DriverDocumentsScreen()),
            ),
          ),

          const SizedBox(height: 20),
          Text(
            'A ride map appears once you accept. Turn-by-turn navigation is '
            'not part of this prototype phase.',
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.outline,
                ),
          ),
        ],
      ),
    );
  }
}

/// Why the driver cannot work yet, and what to do about it.
///
/// Shown only while unverified. It states who decides — an administrator — so a
/// driver is never left guessing why the switch below will not move.
class _VerificationCard extends StatelessWidget {
  const _VerificationCard({required this.onOpen});

  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final profile = context.watch<VerificationController>().profile;
    if (profile == null) return const SizedBox.shrink();

    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final rejected = profile.isRejected;

    return Container(
      key: const Key('verification-card'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: rejected ? scheme.errorContainer : scheme.tertiaryContainer,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                rejected ? Icons.error_outline : Icons.pending_outlined,
                size: 18,
                color: rejected
                    ? scheme.onErrorContainer
                    : scheme.onTertiaryContainer,
              ),
              const SizedBox(width: 8),
              VerificationChip(
                state: profile.verificationState,
                label: profile.verificationStateLabel,
              ),
            ],
          ),
          const SizedBox(height: 10),
          Text(profile.statusSummary, style: theme.textTheme.bodyMedium),
          const SizedBox(height: 10),
          Align(
            alignment: Alignment.centerLeft,
            child: FilledButton.tonal(
              key: const Key('open-verification-button'),
              onPressed: onOpen,
              child: Text(
                profile.needsSubmission
                    ? 'Submit documents'
                    : 'View my documents',
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// ONLINE / OFFLINE switch, with the reason it may be unavailable.
class _AvailabilityCard extends StatelessWidget {
  const _AvailabilityCard();

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<DriverRidesController>();
    final availability = controller.availability;
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final online = controller.isOnline;
    final locked = availability != null && !availability.isVerified;

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color:
            online ? scheme.primaryContainer : scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Row(
        children: [
          Container(
            width: 10,
            height: 10,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: online ? scheme.primary : scheme.outline,
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  availability?.label ?? '—',
                  key: const Key('availability-label'),
                  style: theme.textTheme.titleMedium
                      ?.copyWith(fontWeight: FontWeight.w700),
                ),
                Text(
                  locked
                      ? 'Verification pending — you cannot go online yet'
                      : online
                          ? 'You are receiving ride requests'
                          : 'Go online to receive requests',
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: scheme.outline),
                ),
              ],
            ),
          ),
          Switch(
            key: const Key('availability-switch'),
            value: online,
            onChanged: (locked || controller.busy)
                ? null
                : (value) async {
                    final ok = await controller.setOnline(online: value);
                    if (!ok && context.mounted) {
                      showSnack(
                        context,
                        controller.error ?? 'Could not change availability.',
                      );
                    }
                  },
          ),
        ],
      ),
    );
  }
}

/// A ride request or assigned ride, from the driver's point of view.
class _DriverRideCard extends StatelessWidget {
  const _DriverRideCard({required this.ride, required this.onTap});

  final Ride ride;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  RideStateChip(state: ride.state, label: ride.stateLabel),
                  const Spacer(),
                  Text(
                    rupees(ride.fareAmount),
                    style: theme.textTheme.titleMedium
                        ?.copyWith(fontWeight: FontWeight.w700),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              TripRoute(
                pickup: ride.pickupAddress,
                destination: ride.dropoffAddress,
                dense: true,
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Icon(Icons.person_outline,
                      size: 14, color: theme.colorScheme.outline),
                  const SizedBox(width: 6),
                  Text(
                    ride.student?.fullName ?? 'Student',
                    style: theme.textTheme.bodySmall
                        ?.copyWith(color: theme.colorScheme.outline),
                  ),
                  const SizedBox(width: 12),
                  Icon(ride.isScheduled ? Icons.event : Icons.bolt,
                      size: 14, color: theme.colorScheme.outline),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      friendlyDateTime(ride.pickupAt),
                      style: theme.textTheme.bodySmall
                          ?.copyWith(color: theme.colorScheme.outline),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Exposed so the requests screen can reuse the same card.
class DriverRideCard extends StatelessWidget {
  const DriverRideCard({required this.ride, required this.onTap, super.key});

  final Ride ride;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) =>
      _DriverRideCard(ride: ride, onTap: onTap);
}
