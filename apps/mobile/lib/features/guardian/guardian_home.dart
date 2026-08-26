import 'package:flutter/material.dart';

import '../../shared/phase_notice.dart';

/// Guardian experience — read-only tracking of an authorised student's rides.
class GuardianHome extends StatelessWidget {
  const GuardianHome({super.key});

  @override
  Widget build(BuildContext context) {
    return const PhaseNotice(
      title: 'Guardian',
      description:
          'Read-only tracking of your student\'s active ride, plus ride and '
          'SOS alerts, arrive in a later phase.',
      plannedFeatures: [
        'Live location of the active ride',
        'Driver and vehicle details',
        'Ride start / end notifications',
        'SOS alerts',
      ],
    );
  }
}
