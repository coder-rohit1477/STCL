// Driver dashboard, request queue and the acceptance flow.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/features/driver/driver_home.dart';
import 'package:stcl_mobile/features/driver/ride_request_details_screen.dart';
import 'package:stcl_mobile/features/driver/ride_requests_screen.dart';
import 'package:stcl_mobile/features/rides/models/ride.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

void main() {
  group('DriverHome', () {
    testWidgets('shows ONLINE and the open request queue', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver(
          requests: [rideJson(student: studentJson)],
        );

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);

      expect(find.byKey(const Key('availability-label')), findsOneWidget);
      expect(find.text('Online'), findsOneWidget);
      expect(find.text('You are receiving ride requests'), findsOneWidget);
      expect(find.text('Sarah Sharma'), findsOneWidget);
      expect(find.text('₹259.08'), findsOneWidget);
    });

    testWidgets('an offline driver sees no queue', (tester) async {
      final fake = FakeHttpClient()..stubDriver(online: false);

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);

      expect(find.text('Offline'), findsOneWidget);
      expect(find.text('You are offline'), findsOneWidget);
      expect(
        find.text('Go online to start receiving ride requests.'),
        findsOneWidget,
      );
    });

    testWidgets('an unverified driver cannot toggle online', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()..stubDriver(online: false, verified: false);

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);

      expect(find.text('Awaiting verification'), findsOneWidget);
      expect(
        find.textContaining('must verify your documents'),
        findsOneWidget,
      );

      final toggle = tester.widget<Switch>(
        find.byKey(const Key('availability-switch')),
      );
      // A disabled switch has a null callback — the UI cannot even attempt it.
      expect(toggle.onChanged, isNull);
    });

    testWidgets('toggling offline re-reads availability from the backend', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubDriver(requests: [rideJson(student: studentJson)])
        ..on('POST', '/driver/availability/', body: {
          'availability': 'OFFLINE',
          'is_online': false,
          'is_verified': true,
          'verification_state': 'VERIFIED',
          'can_accept_rides': false,
        });

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);
      expect(find.text('Online'), findsOneWidget);

      await tester.tap(find.byKey(const Key('availability-switch')));
      await tester.pumpAndSettle();

      expect(fake.bodies.last['availability'], 'OFFLINE');
      expect(find.text('Offline'), findsOneWidget);
    });
  });

  group('RideRequestsScreen', () {
    testWidgets('renders the full queue', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver(
          requests: [
            rideJson(student: studentJson),
            rideJson(
              id: 'bbbbbbbb-0000-0000-0000-000000000002',
              student: studentJson,
              fare: '99.00',
            ),
          ],
        );

      final controllers =
          await pumpScreen(tester, const RideRequestsScreen(), fake: fake);
      await controllers.driver.refresh();
      await tester.pumpAndSettle();

      expect(find.text('Ride requests'), findsOneWidget);
      expect(find.text('₹259.08'), findsOneWidget);
      expect(find.text('₹99'), findsOneWidget);
    });

    testWidgets('shows an empty state with no requests', (tester) async {
      final fake = FakeHttpClient()..stubDriver();
      final controllers =
          await pumpScreen(tester, const RideRequestsScreen(), fake: fake);
      await controllers.driver.refresh();
      await tester.pumpAndSettle();

      expect(find.text('No open requests'), findsOneWidget);
    });
  });

  group('RideRequestDetailsScreen', () {
    Ride openRequest() => Ride.fromJson(rideJson(student: studentJson));

    testWidgets('shows the student, trip, time and fare', (tester) async {
      final fake = FakeHttpClient()..stubDriver();

      await pumpScreen(
        tester,
        RideRequestDetailsScreen(ride: openRequest()),
        fake: fake,
      );

      expect(find.text('Ride request'), findsOneWidget);
      expect(find.byKey(const Key('request-student-name')), findsOneWidget);
      expect(find.text('Sarah Sharma'), findsOneWidget);
      expect(find.text('MUJ2427010101'), findsOneWidget);
      expect(find.text('MUJ — Main Gate'), findsOneWidget);
      expect(find.text('Vaishali Nagar'), findsOneWidget);
      expect(find.byKey(const Key('request-fare')), findsOneWidget);
      expect(find.byKey(const Key('accept-ride-button')), findsOneWidget);
    });

    testWidgets('accepting updates the UI to the backend state',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          '/driver/requests/aaaaaaaa-0000-0000-0000-000000000001/accept/',
          body: rideJson(
            state: 'ACCEPTED',
            stateLabel: 'Accepted',
            student: studentJson,
            vehicle: vehicleJson,
          ),
        );

      await pumpScreen(
        tester,
        RideRequestDetailsScreen(ride: openRequest()),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('accept-ride-button')));
      await tester.pumpAndSettle();

      expect(
        fake.wasCalled(
          'POST',
          '/driver/requests/aaaaaaaa-0000-0000-0000-000000000001/accept/',
        ),
        isTrue,
      );
      // Phase 2: accepting hands the driver straight to the lifecycle screen.
      expect(find.byKey(const Key('accept-ride-button')), findsNothing);
      expect(find.text('Active ride'), findsOneWidget);
      expect(find.byKey(const Key('lifecycle-action-button')), findsOneWidget);
    });

    testWidgets('a lost race shows the backend reason, not an exception', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          '/driver/requests/aaaaaaaa-0000-0000-0000-000000000001/accept/',
          body: ['Another driver has already accepted this ride.'],
          status: 400,
        );

      await pumpScreen(
        tester,
        RideRequestDetailsScreen(ride: openRequest()),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('accept-ride-button')));
      await tester.pumpAndSettle();

      expect(
        find.textContaining('Another driver has already accepted'),
        findsWidgets,
      );
      expect(find.textContaining('Exception'), findsNothing);
      // Still an open request from this screen's perspective — not faked as won.
      expect(find.byKey(const Key('accept-ride-button')), findsOneWidget);
    });

    testWidgets('an already-assigned ride offers no accept button', (
      tester,
    ) async {
      final fake = FakeHttpClient()..stubDriver();
      final assigned = Ride.fromJson(
        rideJson(
          state: 'ACCEPTED',
          stateLabel: 'Accepted',
          student: studentJson,
          vehicle: vehicleJson,
        ),
      );

      await pumpScreen(
        tester,
        RideRequestDetailsScreen(ride: assigned),
        fake: fake,
      );

      expect(find.text('Your ride'), findsOneWidget);
      expect(find.byKey(const Key('accept-ride-button')), findsNothing);
    });
  });
}

/// DriverHome expects a Session for the greeting; wrap it in a Scaffold with a
/// stubbed name so the dashboard can be tested in isolation.
class _DriverScaffold extends StatelessWidget {
  const _DriverScaffold();

  @override
  Widget build(BuildContext context) => const Scaffold(body: DriverHome());
}
