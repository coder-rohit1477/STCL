import 'package:flutter/material.dart';

import '../../shared/phase_notice.dart';

/// Driver experience placeholder — same codebase, different role.
class DriverHome extends StatelessWidget {
  const DriverHome({super.key});

  @override
  Widget build(BuildContext context) {
    return const PhaseNotice(
      title: 'Driver',
      description:
          'Ride requests, navigation and availability toggling are scheduled '
          'for later phases.',
      plannedFeatures: [
        'Go online / offline',
        'Accept or reject ride requests',
        'Navigate to pickup',
        'Document verification status',
        'Earnings and ratings',
      ],
    );
  }
}
