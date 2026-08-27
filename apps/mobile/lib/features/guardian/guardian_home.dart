import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../../shared/status_chip.dart';
import '../../shared/trip_route.dart';
import '../auth/session.dart';
import '../rides/models/ride.dart';
import 'guardian_controller.dart';
import 'guardian_ride_screen.dart';
import 'models/guardian_student.dart';

/// The guardian's dashboard.
///
/// Read-only throughout. A guardian sees the students who authorised them, any
/// ride currently under way, and can open one to watch its state and the
/// driver's location. There is no control here that changes anything.
class GuardianHome extends StatefulWidget {
  const GuardianHome({super.key});

  @override
  State<GuardianHome> createState() => _GuardianHomeState();
}

class _GuardianHomeState extends State<GuardianHome> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<GuardianController>().refresh();
    });
  }

  Future<void> _refresh() => context.read<GuardianController>().refresh();

  void _open(Ride ride) {
    Navigator.of(context)
        .push(
      MaterialPageRoute(builder: (_) => GuardianRideScreen(ride: ride)),
    )
        .then((_) {
      if (mounted) _refresh();
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<GuardianController>();
    final name = context.watch<Session>().fullName ?? 'there';
    final theme = Theme.of(context);

    return RefreshIndicator(
      onRefresh: _refresh,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
        children: [
          Text(
            'Hi ${name.split(' ').first}',
            style: theme.textTheme.headlineMedium,
          ),
          const SizedBox(height: 2),
          Text(
            controller.hasStudents
                ? 'Following ${controller.students.length} '
                    '${controller.students.length == 1 ? 'student' : 'students'}'
                : 'Nobody has added you yet',
            style: theme.textTheme.bodyMedium?.copyWith(
              color: theme.colorScheme.outline,
            ),
          ),
          const SizedBox(height: 20),

          if (controller.error != null) ...[
            ErrorPanel(message: controller.error!, onRetry: _refresh),
            const SizedBox(height: 16),
          ],

          // Rides under way come first — that is why a guardian opens the app.
          if (controller.activeRides.isNotEmpty) ...[
            Text('Happening now', style: theme.textTheme.titleMedium),
            const SizedBox(height: 8),
            for (final ride in controller.activeRides)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: _ActiveRideCard(
                  ride: ride,
                  student: controller.studentFor(ride),
                  onTap: () => _open(ride),
                ),
              ),
            const SizedBox(height: 20),
          ] else if (controller.hasStudents) ...[
            const _NoActiveRides(),
            const SizedBox(height: 20),
          ],

          Text('Students', style: theme.textTheme.titleMedium),
          const SizedBox(height: 8),
          if (!controller.hasStudents)
            const EmptyState(
              icon: Icons.family_restroom_outlined,
              title: 'No students yet',
              description:
                  'A student adds you from their own STCL app using your phone '
                  'number. Once they do, their rides appear here.',
            )
          else
            for (final student in controller.students)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: _StudentCard(student: student),
              ),

          const SizedBox(height: 20),
          Text(
            'You have read-only access. Only the student can change what you '
            'see.',
            textAlign: TextAlign.center,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.outline,
            ),
          ),
        ],
      ),
    );
  }
}

class _ActiveRideCard extends StatelessWidget {
  const _ActiveRideCard({
    required this.ride,
    required this.student,
    required this.onTap,
  });

  final Ride ride;
  final GuardianStudent? student;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return InkWell(
      key: const Key('guardian-active-ride-card'),
      onTap: onTap,
      borderRadius: BorderRadius.circular(16),
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: scheme.primaryContainer,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                RideStateChip(state: ride.state, label: ride.stateLabel),
                const Spacer(),
                Icon(Icons.chevron_right, color: scheme.onPrimaryContainer),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              student?.fullName ?? ride.student?.fullName ?? 'Student',
              style: theme.textTheme.titleMedium?.copyWith(
                color: scheme.onPrimaryContainer,
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 10),
            TripRoute(
              pickup: ride.pickupAddress,
              destination: ride.dropoffAddress,
              dense: true,
            ),
            if (ride.driver != null) ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  Icon(Icons.person,
                      size: 15, color: scheme.onPrimaryContainer),
                  const SizedBox(width: 6),
                  Text(
                    ride.driver!.fullName,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: scheme.onPrimaryContainer,
                    ),
                  ),
                  if (ride.vehicle != null) ...[
                    const SizedBox(width: 12),
                    Icon(
                      Icons.directions_car,
                      size: 15,
                      color: scheme.onPrimaryContainer,
                    ),
                    const SizedBox(width: 6),
                    Text(
                      ride.vehicle!.registrationNumber,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: scheme.onPrimaryContainer,
                      ),
                    ),
                  ],
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _NoActiveRides extends StatelessWidget {
  const _NoActiveRides();

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      key: const Key('guardian-no-active-rides'),
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        children: [
          Icon(Icons.check_circle_outline, color: theme.colorScheme.outline),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              'No rides under way right now.',
              style: theme.textTheme.bodyMedium,
            ),
          ),
        ],
      ),
    );
  }
}

/// What this guardian may see for one student — set by the student, shown here
/// so the boundaries are never a mystery.
class _StudentCard extends StatelessWidget {
  const _StudentCard({required this.student});

  final GuardianStudent student;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                CircleAvatar(
                  radius: 18,
                  backgroundColor: theme.colorScheme.secondaryContainer,
                  child: Text(
                    student.firstName.characters.first,
                    style: TextStyle(
                      color: theme.colorScheme.onSecondaryContainer,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(student.fullName,
                          style: theme.textTheme.titleMedium),
                      Text(
                        [
                          if (student.relationship.isNotEmpty)
                            student.relationship,
                          student.universityId,
                        ].join(' · '),
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.outline,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const Divider(height: 22),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                _PermissionChip(
                  label: 'Live location',
                  granted: student.canViewLiveLocation,
                ),
                _PermissionChip(
                  label: 'Ride updates',
                  granted: student.receivesRideNotifications,
                ),
                _PermissionChip(
                  label: 'SOS alerts',
                  granted: student.receivesSosAlerts,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _PermissionChip extends StatelessWidget {
  const _PermissionChip({required this.label, required this.granted});

  final String label;
  final bool granted;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color:
            granted ? scheme.primaryContainer : scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        children: [
          Icon(
            granted ? Icons.check : Icons.block,
            size: 13,
            color: granted ? scheme.onPrimaryContainer : scheme.outline,
          ),
          const SizedBox(width: 5),
          Text(
            label,
            style: theme.textTheme.labelMedium?.copyWith(
              color: granted ? scheme.onPrimaryContainer : scheme.outline,
            ),
          ),
        ],
      ),
    );
  }
}
