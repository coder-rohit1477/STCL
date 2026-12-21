// Live tracking: the polling controller, and the card that renders it.
//
// The controller's whole job is deciding *when* to ask the backend. It never
// moves a driver, advances a state, or invents a coordinate — every assertion
// below checks that the displayed value came from a response.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/core/domain/generated.dart';
import 'package:stcl_mobile/features/rides/live_track.dart';
import 'package:stcl_mobile/features/rides/models/ride_track.dart';
import 'package:stcl_mobile/features/rides/ride_controllers.dart';
import 'package:stcl_mobile/features/rides/rides_repository.dart';
import 'package:stcl_mobile/features/student/live_tracking_card.dart';
import 'package:stcl_mobile/features/student/ride_details_screen.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

const _rideId = 'aaaaaaaa-0000-0000-0000-000000000001';

RideTrackingController controllerFor(
  FakeHttpClient fake, {
  Duration interval = const Duration(seconds: 4),
}) =>
    RideTrackingController(
      RidesRepository(fakeApiClient(fake)),
      interval: interval,
    );

Widget wrapCard(
  RideTrack track, {
  TrackingMode mode = TrackingMode.polling,
  DateTime? polledAt,
}) =>
    MaterialApp(
      home: Scaffold(
        body: LiveTrackingCard(
          track: track,
          mode: mode,
          lastPolledAt: polledAt,
        ),
      ),
    );

RideTrack trackFrom(Map<String, dynamic> json) => RideTrack.fromJson(json);

Map<String, dynamic> trackJson({
  String state = 'DRIVER_ARRIVING',
  String stateLabel = 'Driver arriving',
  String? leg = 'APPROACH',
  double legProgress = 0.5,
  bool hasArrived = false,
  bool isTrackable = true,
  List<Map<String, dynamic>> trail = const [],
  String? distanceRemainingKm = '1.25',
  int? etaMinutes = 4,
  String etaBasis = 'ESTIMATE_FIXED_SPEED',
  String mapMode = 'CANVAS',
  String? staticUrl,
}) =>
    {
      'ride_id': _rideId,
      'state': state,
      'state_label': stateLabel,
      'has_arrived': hasArrived,
      'is_trackable': isTrackable,
      'leg': leg,
      'leg_progress': legProgress,
      'latest': trail.isEmpty ? null : trail.last,
      'trail': trail,
      'distance_remaining_km': trail.isEmpty ? null : distanceRemainingKm,
      'eta_minutes': trail.isEmpty ? null : etaMinutes,
      'eta_basis': etaBasis,
      'route_distance_km': '19.09',
      'map': mapJson(
        mode: mapMode,
        staticUrl: staticUrl,
        driver: trail.isEmpty ? null : const {'x': 0.4, 'y': 0.55},
        trail: [
          for (var index = 0; index < trail.length; index++)
            {'x': 0.1 + index * 0.1, 'y': 0.2 + index * 0.08},
        ],
      ),
      'updated_at': '2026-08-27T12:00:00Z',
    };

void main() {
  group('RideTrack model', () {
    test('decodes a full payload', () {
      final track = trackFrom(
        trackJson(
          trail: [
            pingJson(latitude: '26.836132', longitude: '75.546540'),
            pingJson(latitude: '26.837003', longitude: '75.548860'),
          ],
        ),
      );

      expect(track.rideId, _rideId);
      expect(track.state, RideState.driverArriving);
      expect(track.leg, TrackLeg.approach);
      expect(track.legProgress, 0.5);
      expect(track.isTrackable, isTrue);
      expect(track.hasLocation, isTrue);
      expect(track.latest!.coordinates, '26.837003, 75.548860');
      expect(track.trail, hasLength(2));
      expect(track.distanceRemainingKm, '1.25');
      expect(track.isFinished, isFalse);
    });

    test('handles a ride with no location yet', () {
      final track = trackFrom(trackJson());
      expect(track.hasLocation, isFalse);
      expect(track.latest, isNull);
      expect(track.distanceRemainingKm, isNull);
    });

    test('handles a ride that is not trackable', () {
      final track = trackFrom(
        trackJson(state: 'ACCEPTED', leg: null, isTrackable: false),
      );
      expect(track.leg, isNull);
      expect(track.isTrackable, isFalse);
    });

    test('recognises a finished ride', () {
      for (final state in ['COMPLETED', 'CANCELLED']) {
        final track = trackFrom(
          trackJson(state: state, leg: null, isTrackable: false),
        );
        expect(track.isFinished, isTrue, reason: state);
      }
    });

    test('rejects an unknown leg rather than guessing', () {
      expect(() => TrackLeg.fromWire('TELEPORT'), throwsArgumentError);
      expect(TrackLeg.fromWire(null), isNull);
    });
  });

  group('RideTrackingController', () {
    test('fetches once on start', () async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/$_rideId/track/', body: trackJson());
      final controller = controllerFor(fake);
      addTearDown(controller.dispose);

      controller.start(_rideId);
      await Future<void>.delayed(Duration.zero);

      expect(fake.wasCalled('GET', '/rides/$_rideId/track/'), isTrue);
      expect(controller.track, isNotNull);
      expect(controller.isPolling, isTrue);
      controller.stop();
    });

    test('polls repeatedly on its interval', () async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/$_rideId/track/', body: trackJson());
      final controller = controllerFor(
        fake,
        interval: const Duration(milliseconds: 20),
      );
      addTearDown(controller.dispose);

      controller.start(_rideId);
      await Future<void>.delayed(const Duration(milliseconds: 90));
      controller.stop();

      final polls = fake.calls
          .where((call) => call == 'GET /rides/$_rideId/track/')
          .length;
      expect(polls, greaterThan(2), reason: 'should have polled several times');
    });

    test('stop() halts polling', () async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/$_rideId/track/', body: trackJson());
      final controller = controllerFor(
        fake,
        interval: const Duration(milliseconds: 20),
      );
      addTearDown(controller.dispose);

      controller.start(_rideId);
      await Future<void>.delayed(const Duration(milliseconds: 30));
      controller.stop();
      final afterStop = fake.calls.length;

      await Future<void>.delayed(const Duration(milliseconds: 60));
      expect(fake.calls.length, afterStop, reason: 'no polls after stop()');
      expect(controller.isPolling, isFalse);
    });

    test('stops polling by itself once the ride finishes', () async {
      final fake = FakeHttpClient()
        ..on(
          'GET',
          '/rides/$_rideId/track/',
          body: trackJson(state: 'COMPLETED', leg: null, isTrackable: false),
        );
      final controller = controllerFor(
        fake,
        interval: const Duration(milliseconds: 20),
      );
      addTearDown(controller.dispose);

      controller.start(_rideId);
      await Future<void>.delayed(const Duration(milliseconds: 60));

      expect(controller.isPolling, isFalse);
      expect(controller.track!.isFinished, isTrue);
    });

    test('surfaces a failure as a readable message and keeps polling',
        () async {
      final fake = FakeHttpClient()
        ..on(
          'GET',
          '/rides/$_rideId/track/',
          body: {'detail': ''},
          status: 500,
        );
      final controller = controllerFor(fake);
      addTearDown(controller.dispose);

      controller.start(_rideId);
      await Future<void>.delayed(Duration.zero);

      expect(controller.error, contains('STCL server had a problem'));
      expect(controller.error, isNot(contains('Exception')));
      controller.stop();
    });

    test('pollOnce does nothing before start', () async {
      final fake = FakeHttpClient();
      final controller = controllerFor(fake);
      addTearDown(controller.dispose);

      expect(await controller.pollOnce(), isFalse);
      expect(fake.calls, isEmpty);
    });

    test('records when it last polled', () async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/$_rideId/track/', body: trackJson());
      final controller = controllerFor(fake);
      addTearDown(controller.dispose);

      expect(controller.lastPolledAt, isNull);
      controller.start(_rideId);
      await Future<void>.delayed(Duration.zero);
      expect(controller.lastPolledAt, isNotNull);
      controller.stop();
    });
  });

  group('LiveTrackingCard', () {
    testWidgets('shows the driver position, distance and progress', (
      tester,
    ) async {
      await tester.pumpWidget(
        wrapCard(
          trackFrom(
            trackJson(
              legProgress: 0.625,
              trail: [
                pingJson(latitude: '26.836132', longitude: '75.546540'),
                pingJson(latitude: '26.839616', longitude: '75.555820'),
              ],
            ),
          ),
          polledAt: DateTime(2026, 8, 27, 12, 5),
        ),
      );

      expect(find.byKey(const Key('live-tracking-card')), findsOneWidget);
      expect(find.text('On the way to pickup'), findsOneWidget);
      expect(find.text('26.839616, 75.555820'), findsOneWidget);
      expect(find.text('1.25 km'), findsOneWidget);
      expect(find.text('2 updates received'), findsOneWidget);

      final bar = tester.widget<LinearProgressIndicator>(
        find.byKey(const Key('leg-progress-bar')),
      );
      expect(bar.value, 0.625);
    });

    testWidgets('labels the trip leg differently', (tester) async {
      await tester.pumpWidget(
        wrapCard(
          trackFrom(
            trackJson(
              state: 'IN_PROGRESS',
              stateLabel: 'In progress',
              leg: 'TRIP',
              trail: [pingJson()],
            ),
          ),
        ),
      );

      expect(find.text('On the way to destination'), findsOneWidget);
      expect(find.text('Destination'), findsOneWidget);
    });

    testWidgets('explains that tracking has not started', (tester) async {
      await tester.pumpWidget(
        wrapCard(
          trackFrom(
            trackJson(state: 'ACCEPTED', leg: null, isTrackable: false),
          ),
        ),
      );

      expect(find.byKey(const Key('tracking-not-started')), findsOneWidget);
      expect(find.byKey(const Key('driver-coordinates')), findsNothing);
    });

    testWidgets('explains that no location has arrived yet', (tester) async {
      await tester.pumpWidget(wrapCard(trackFrom(trackJson())));

      expect(
          find.byKey(const Key('tracking-awaiting-location')), findsOneWidget);
      expect(find.byKey(const Key('driver-coordinates')), findsNothing);
    });

    testWidgets('discloses that the feed is simulated', (tester) async {
      await tester.pumpWidget(
        wrapCard(
          trackFrom(trackJson(trail: [pingJson(isSimulated: true)])),
        ),
      );
      expect(find.byKey(const Key('simulated-notice')), findsOneWidget);
    });

    testWidgets('does not claim simulation for a real device ping', (
      tester,
    ) async {
      await tester.pumpWidget(
        wrapCard(
          trackFrom(trackJson(trail: [pingJson(isSimulated: false)])),
        ),
      );
      expect(find.byKey(const Key('simulated-notice')), findsNothing);
    });

    testWidgets('says Live only when pushed, Updating when polled',
        (tester) async {
      final track = trackFrom(trackJson(trail: [pingJson()]));
      await tester.pumpWidget(wrapCard(track, mode: TrackingMode.live));
      expect(find.text('Live'), findsOneWidget);

      await tester.pumpWidget(wrapCard(track));
      expect(find.text('Updating'), findsOneWidget);
      expect(find.text('Live'), findsNothing);

      await tester.pumpWidget(wrapCard(track, mode: TrackingMode.stopped));
      expect(find.text('Paused'), findsOneWidget);
    });
  });

  group('RideDetailsScreen — live tracking', () {
    testWidgets('starts polling and renders the driver location', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'DRIVER_ARRIVING',
            stateLabel: 'Driver arriving',
            driver: driverJson,
            vehicle: vehicleJson,
            isTrackable: true,
            allowedTransitions: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        )
        ..on(
          'GET',
          '/rides/$_rideId/track/',
          body: trackJson(
            legProgress: 0.375,
            trail: [pingJson(latitude: '26.838745', longitude: '75.553500')],
          ),
        );

      final controllers = await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      expect(fake.wasCalled('GET', '/rides/$_rideId/track/'), isTrue);
      expect(find.byKey(const Key('live-tracking-card')), findsOneWidget);
      expect(find.text('26.838745, 75.553500'), findsOneWidget);
      expect(controllers.tracking.isPolling, isTrue);
    });

    testWidgets('a later poll shows the driver having moved', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'DRIVER_ARRIVING',
            stateLabel: 'Driver arriving',
            driver: driverJson,
            isTrackable: true,
          ),
        )
        ..on(
          'GET',
          '/rides/$_rideId/track/',
          body: trackJson(
            legProgress: 0.25,
            trail: [pingJson(latitude: '26.836132', longitude: '75.546540')],
          ),
        );

      final controllers = await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );
      expect(find.text('26.836132, 75.546540'), findsOneWidget);

      // The backend reports a new position.
      fake.on(
        'GET',
        '/rides/$_rideId/track/',
        body: trackJson(
          legProgress: 0.75,
          trail: [
            pingJson(latitude: '26.836132', longitude: '75.546540'),
            pingJson(latitude: '26.841358', longitude: '75.560460'),
          ],
        ),
      );
      await controllers.tracking.pollOnce();
      await settle(tester);

      expect(find.text('26.841358, 75.560460'), findsOneWidget);
      expect(find.text('2 updates received'), findsOneWidget);
      final bar = tester.widget<LinearProgressIndicator>(
        find.byKey(const Key('leg-progress-bar')),
      );
      expect(bar.value, 0.75);
    });

    testWidgets('no tracking card on a finished ride', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(state: 'COMPLETED', stateLabel: 'Completed'),
        )
        ..on(
          'GET',
          '/rides/$_rideId/track/',
          body: trackJson(state: 'COMPLETED', leg: null, isTrackable: false),
        );

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      expect(find.byKey(const Key('live-tracking-card')), findsNothing);
      // The map now leads the screen, so the notice sits below the fold.
      await tester.scrollUntilVisible(
        find.byKey(const Key('student-terminal-notice')),
        200,
      );
      expect(find.byKey(const Key('student-terminal-notice')), findsOneWidget);
    });

    testWidgets('leaving the screen stops the polling', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'DRIVER_ARRIVING',
            stateLabel: 'Driver arriving',
            driver: driverJson,
            isTrackable: true,
          ),
        )
        ..on('GET', '/rides/$_rideId/track/', body: trackJson());

      final controllers = await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );
      expect(controllers.tracking.isPolling, isTrue);

      // Replace the screen: dispose() must cancel the timer.
      await tester.pumpWidget(const MaterialApp(home: SizedBox()));
      await settle(tester);

      expect(controllers.tracking.isPolling, isFalse);
    });
  });
}
