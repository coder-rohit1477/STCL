// The driver's lifecycle controls, and cancellation from both sides.
//
// Every action goes through the real ApiClient/repository/controller stack
// against a scripted HTTP layer, so what the screen shows is always what the
// (stubbed) backend returned — never an optimistic local guess.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/features/driver/driver_active_ride_screen.dart';
import 'package:stcl_mobile/features/rides/models/ride.dart';
import 'package:stcl_mobile/features/student/ride_details_screen.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

const _rideId = 'aaaaaaaa-0000-0000-0000-000000000001';

Ride rideIn(
  String state, {
  String? label,
  bool hasArrived = false,
  bool isTrackable = false,
  List<String> allowed = const [],
}) =>
    Ride.fromJson(
      rideJson(
        state: state,
        stateLabel: label ?? state,
        student: studentJson,
        vehicle: vehicleJson,
        hasArrived: hasArrived,
        isTrackable: isTrackable,
        allowedTransitions: allowed,
      ),
    );

String path(String action) => '/driver/rides/$_rideId/$action/';

void main() {
  group('DriverActiveRideScreen — one action per state', () {
    testWidgets('ACCEPTED offers "I\'m on my way"', (tester) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn('ACCEPTED', label: 'Accepted', allowed: const [
            'DRIVER_ARRIVING',
            'CANCELLED',
          ]),
        ),
        fake: fake,
      );

      expect(find.text("I'm on my way"), findsOneWidget);
      expect(find.text('Start trip'), findsNothing);
      expect(find.text('Complete trip'), findsNothing);
      // Not trackable yet, so no location feed.
      expect(find.byKey(const Key('location-feed-card')), findsNothing);
    });

    testWidgets('DRIVER_ARRIVING before arrival offers "I\'ve arrived"', (
      tester,
    ) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'DRIVER_ARRIVING',
            label: 'Driver arriving',
            isTrackable: true,
            allowed: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        ),
        fake: fake,
      );

      expect(find.text("I've arrived"), findsOneWidget);
      expect(find.text('Start trip'), findsNothing);
      // Trackable now, so the location feed appears.
      expect(find.byKey(const Key('location-feed-card')), findsOneWidget);
    });

    testWidgets('after arrival offers "Start trip" and says waiting', (
      tester,
    ) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'DRIVER_ARRIVING',
            label: 'Driver arriving',
            hasArrived: true,
            isTrackable: true,
            allowed: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        ),
        fake: fake,
      );

      expect(find.text('Start trip'), findsOneWidget);
      expect(find.text("I've arrived"), findsNothing);
      expect(find.text('Waiting at pickup'), findsOneWidget);
    });

    testWidgets('IN_PROGRESS offers "Complete trip"', (tester) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'IN_PROGRESS',
            label: 'In progress',
            isTrackable: true,
            allowed: const ['COMPLETED'],
          ),
        ),
        fake: fake,
      );

      expect(find.text('Complete trip'), findsOneWidget);
      // COMPLETED is the only legal next state, so no cancel affordance.
      expect(find.byKey(const Key('driver-cancel-button')), findsNothing);
    });

    testWidgets('COMPLETED offers no action at all', (tester) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn('COMPLETED', label: 'Completed'),
        ),
        fake: fake,
      );

      expect(find.byKey(const Key('lifecycle-action-button')), findsNothing);
      expect(find.textContaining('Ride complete'), findsOneWidget);
    });
  });

  group('DriverActiveRideScreen — actions call the backend', () {
    testWidgets('mark arriving posts and renders the returned state', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          path('arriving'),
          body: rideJson(
            state: 'DRIVER_ARRIVING',
            stateLabel: 'Driver arriving',
            student: studentJson,
            isTrackable: true,
            allowedTransitions: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        );

      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn('ACCEPTED', label: 'Accepted', allowed: const [
            'DRIVER_ARRIVING',
            'CANCELLED',
          ]),
        ),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('lifecycle-action-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', path('arriving')), isTrue);
      // The screen advanced only because the backend said so.
      expect(find.text("I've arrived"), findsOneWidget);
    });

    testWidgets('start trip posts and advances to IN_PROGRESS', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          path('start'),
          body: rideJson(
            state: 'IN_PROGRESS',
            stateLabel: 'In progress',
            student: studentJson,
            isTrackable: true,
            allowedTransitions: const ['COMPLETED'],
          ),
        );

      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'DRIVER_ARRIVING',
            label: 'Driver arriving',
            hasArrived: true,
            isTrackable: true,
            allowed: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        ),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('lifecycle-action-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', path('start')), isTrue);
      expect(find.text('Complete trip'), findsOneWidget);
    });

    testWidgets('complete trip posts and ends the ride', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          path('complete'),
          body: rideJson(
            state: 'COMPLETED',
            stateLabel: 'Completed',
            student: studentJson,
          ),
        );

      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'IN_PROGRESS',
            label: 'In progress',
            isTrackable: true,
            allowed: const ['COMPLETED'],
          ),
        ),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('lifecycle-action-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', path('complete')), isTrue);
      expect(find.byKey(const Key('lifecycle-action-button')), findsNothing);
      expect(find.textContaining('Ride complete'), findsOneWidget);
    });

    testWidgets(
        'a refused transition shows the backend reason and does not '
        'advance the UI', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          path('start'),
          body: {
            'detail': 'Cannot move ride from ACCEPTED to IN_PROGRESS. '
                'Allowed from ACCEPTED: DRIVER_ARRIVING, CANCELLED.',
          },
          status: 409,
        );

      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'DRIVER_ARRIVING',
            label: 'Driver arriving',
            hasArrived: true,
            isTrackable: true,
            allowed: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        ),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('lifecycle-action-button')));
      await settle(tester);

      expect(find.textContaining('Cannot move ride'), findsWidgets);
      expect(find.textContaining('Exception'), findsNothing);
      // Still offering the same action — nothing was faked forward.
      expect(find.text('Start trip'), findsOneWidget);
    });

    testWidgets('the timeline shows backend timestamps', (tester) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'IN_PROGRESS',
            label: 'In progress',
            hasArrived: true,
            isTrackable: true,
            allowed: const ['COMPLETED'],
          ),
        ),
        fake: fake,
      );

      // The timeline is reference detail at the bottom of the list.
      await tester.scrollUntilVisible(
        find.byKey(const Key('lifecycle-timeline')),
        200,
      );
      await settle(tester);

      expect(find.byKey(const Key('lifecycle-timeline')), findsOneWidget);
      expect(find.text('Accepted'), findsOneWidget);
      expect(find.text('On the way'), findsOneWidget);
      expect(find.text('Arrived at pickup'), findsOneWidget);
      expect(find.text('Trip started'), findsOneWidget);
      expect(find.text('Completed'), findsOneWidget);
    });
  });

  group('DriverActiveRideScreen — simulated location feed', () {
    testWidgets('sending a location calls the server and shows the point', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          '/driver/rides/$_rideId/location/simulate/',
          body: pingJson(latitude: '26.837003', longitude: '75.548860'),
          status: 201,
        );

      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'DRIVER_ARRIVING',
            label: 'Driver arriving',
            isTrackable: true,
            allowed: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        ),
        fake: fake,
      );

      expect(find.textContaining('No location sent yet'), findsOneWidget);

      await tester.tap(find.byKey(const Key('send-location-button')));
      await settle(tester);

      expect(
        fake.wasCalled('POST', '/driver/rides/$_rideId/location/simulate/'),
        isTrue,
      );
      expect(find.textContaining('26.837003, 75.548860'), findsWidgets);
    });

    testWidgets('the feed is labelled as simulated, not real GPS', (
      tester,
    ) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'DRIVER_ARRIVING',
            label: 'Driver arriving',
            isTrackable: true,
            allowed: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        ),
        fake: fake,
      );

      expect(find.text('SIMULATED'), findsOneWidget);
      expect(find.textContaining('calculated and stored'), findsOneWidget);
    });

    testWidgets('a rejected location shows the reason', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          '/driver/rides/$_rideId/location/simulate/',
          body: ['Location can only be recorded while a ride is under way.'],
          status: 400,
        );

      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn(
            'DRIVER_ARRIVING',
            label: 'Driver arriving',
            isTrackable: true,
            allowed: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        ),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('send-location-button')));
      await settle(tester);

      expect(find.textContaining('under way'), findsWidgets);
    });
  });

  group('Cancellation — driver', () {
    testWidgets('cancel is offered while CANCELLED is a legal next state', (
      tester,
    ) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn('ACCEPTED', label: 'Accepted', allowed: const [
            'DRIVER_ARRIVING',
            'CANCELLED',
          ]),
        ),
        fake: fake,
      );

      expect(find.byKey(const Key('driver-cancel-button')), findsOneWidget);
    });

    testWidgets('confirming posts the cancellation', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on(
          'POST',
          '/rides/$_rideId/cancel/',
          body: rideJson(
            state: 'CANCELLED',
            stateLabel: 'Cancelled',
            student: studentJson,
          ),
        );

      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn('ACCEPTED', label: 'Accepted', allowed: const [
            'DRIVER_ARRIVING',
            'CANCELLED',
          ]),
        ),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('driver-cancel-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-driver-cancel')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/rides/$_rideId/cancel/'), isTrue);
      expect(fake.bodies.last['reason'], 'Cancelled by driver');
      expect(find.textContaining('was cancelled'), findsOneWidget);
    });

    testWidgets('backing out of the dialog posts nothing', (tester) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: rideIn('ACCEPTED', label: 'Accepted', allowed: const [
            'DRIVER_ARRIVING',
            'CANCELLED',
          ]),
        ),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('driver-cancel-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Keep ride'));
      await settle(tester);

      expect(fake.wasCalled('POST', '/rides/$_rideId/cancel/'), isFalse);
    });
  });

  group('Cancellation — student', () {
    testWidgets('cancel is offered on a cancellable ride', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'ACCEPTED',
            stateLabel: 'Accepted',
            driver: driverJson,
            vehicle: vehicleJson,
            allowedTransitions: const ['DRIVER_ARRIVING', 'CANCELLED'],
          ),
        )
        ..stubTrack(_rideId, state: 'ACCEPTED', leg: null, isTrackable: false);

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      expect(find.byKey(const Key('student-cancel-button')), findsOneWidget);
    });

    testWidgets('cancel is hidden once the trip is under way', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'IN_PROGRESS',
            stateLabel: 'In progress',
            driver: driverJson,
            vehicle: vehicleJson,
            isTrackable: true,
            allowedTransitions: const ['COMPLETED'],
          ),
        )
        ..stubTrack(_rideId, state: 'IN_PROGRESS', leg: 'TRIP');

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      expect(find.byKey(const Key('student-cancel-button')), findsNothing);
    });

    testWidgets('confirming posts the cancellation and stops polling', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'ACCEPTED',
            stateLabel: 'Accepted',
            driver: driverJson,
            allowedTransitions: const ['DRIVER_ARRIVING', 'CANCELLED'],
          ),
        )
        ..stubTrack(_rideId, state: 'ACCEPTED', leg: null, isTrackable: false)
        ..on(
          'POST',
          '/rides/$_rideId/cancel/',
          body: rideJson(
            state: 'CANCELLED',
            stateLabel: 'Cancelled',
            cancelledByRole: 'STUDENT',
          ),
        );

      final controllers = await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('student-cancel-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-student-cancel')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/rides/$_rideId/cancel/'), isTrue);
      expect(controllers.tracking.isPolling, isFalse);
    });

    testWidgets('a refused cancellation surfaces the backend reason', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'ACCEPTED',
            stateLabel: 'Accepted',
            driver: driverJson,
            allowedTransitions: const ['DRIVER_ARRIVING', 'CANCELLED'],
          ),
        )
        ..stubTrack(_rideId, state: 'ACCEPTED', leg: null, isTrackable: false)
        ..on(
          'POST',
          '/rides/$_rideId/cancel/',
          body: ['A student cannot cancel a ride that is IN_PROGRESS.'],
          status: 400,
        );

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('student-cancel-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-student-cancel')));
      await settle(tester);

      expect(find.textContaining('cannot cancel'), findsWidgets);
      expect(find.textContaining('Exception'), findsNothing);
    });

    testWidgets('a driver cancellation is explained to the student', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'CANCELLED',
            stateLabel: 'Cancelled',
            cancelledByRole: 'DRIVER',
          ),
        )
        ..stubTrack(_rideId, state: 'CANCELLED', leg: null, isTrackable: false);

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      await tester.scrollUntilVisible(
        find.byKey(const Key('student-terminal-notice')),
        200,
      );
      expect(find.byKey(const Key('student-terminal-notice')), findsOneWidget);
      expect(
        find.textContaining('Your driver cancelled this ride'),
        findsOneWidget,
      );
    });
  });
}
