import 'package:flutter/material.dart';

import '../../shared/phase_notice.dart';

/// Student experience placeholder.
///
/// Booking, tracking, payments and SOS screens land in later phases; this proves
/// role-based routing selects the Student shell.
class StudentHome extends StatelessWidget {
  const StudentHome({super.key});

  @override
  Widget build(BuildContext context) {
    return const PhaseNotice(
      title: 'Student',
      description:
          'Ride booking, live tracking, subscriptions and the SOS button are '
          'scheduled for later phases.',
      plannedFeatures: [
        'Book now / schedule a ride',
        'Live ride tracking',
        'Monthly subscription',
        'SOS emergency button',
        'Ride history and ratings',
      ],
    );
  }
}
