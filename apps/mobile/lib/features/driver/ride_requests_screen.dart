import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../shared/feedback.dart';
import '../rides/ride_controllers.dart';
import 'driver_home.dart';
import 'ride_request_details_screen.dart';

/// The full queue of open ride requests.
class RideRequestsScreen extends StatelessWidget {
  const RideRequestsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<DriverRidesController>();

    return Scaffold(
      appBar: AppBar(title: const Text('Ride requests')),
      body: RefreshIndicator(
        onRefresh: controller.refresh,
        child: controller.requests.isEmpty
            ? ListView(
                children: [
                  const SizedBox(height: 60),
                  if (controller.error != null)
                    Padding(
                      padding: const EdgeInsets.all(16),
                      child: ErrorPanel(
                        message: controller.error!,
                        onRetry: controller.refresh,
                      ),
                    )
                  else
                    EmptyState(
                      icon: controller.canAcceptRides
                          ? Icons.inbox_outlined
                          : Icons.toggle_off_outlined,
                      title: controller.canAcceptRides
                          ? 'No open requests'
                          : 'Not receiving requests',
                      description: controller.canAcceptRides
                          ? 'Pull down to check again.'
                          : 'Go online from the dashboard to see requests.',
                    ),
                ],
              )
            : ListView.separated(
                padding: const EdgeInsets.all(16),
                itemCount: controller.requests.length,
                separatorBuilder: (_, __) => const SizedBox(height: 10),
                itemBuilder: (context, index) {
                  final ride = controller.requests[index];
                  return DriverRideCard(
                    ride: ride,
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) => RideRequestDetailsScreen(ride: ride),
                      ),
                    ),
                  );
                },
              ),
      ),
    );
  }
}
