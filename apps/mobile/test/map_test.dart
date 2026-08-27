import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/core/domain/generated.dart';
import 'package:stcl_mobile/features/driver/driver_active_ride_screen.dart';
import 'package:stcl_mobile/features/guardian/guardian_ride_screen.dart';
import 'package:stcl_mobile/features/maps/ride_map_view.dart';
import 'package:stcl_mobile/features/rides/models/ride.dart';
import 'package:stcl_mobile/features/rides/models/ride_track.dart';
import 'package:stcl_mobile/features/student/ride_details_screen.dart';
import 'package:stcl_mobile/shared/theme.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

const _rideId = 'aaaaaaaa-0000-0000-0000-000000000001';

RideMap mapFrom(Map<String, dynamic> json) => RideMap.fromJson(json);

/// Pump the map widget on its own, so renderer choice can be checked directly.
Future<void> pumpMap(WidgetTester tester, RideMap map) => tester.pumpWidget(
      MaterialApp(
        theme: buildTheme(Brightness.light),
        home: Scaffold(body: RideMapView(map: map)),
      ),
    );

Ride tripRide() => Ride.fromJson(
      rideJson(
        state: 'IN_PROGRESS',
        stateLabel: 'In progress',
        driver: driverJson,
        vehicle: vehicleJson,
        isTrackable: true,
        allowedTransitions: const ['COMPLETED'],
      ),
    );

Ride driverTripRide() => Ride.fromJson(
      rideJson(
        state: 'IN_PROGRESS',
        stateLabel: 'In progress',
        student: studentJson,
        isTrackable: true,
        allowedTransitions: const ['COMPLETED'],
      ),
    );

void main() {
  group('RideMap model', () {
    test('decodes the canvas fallback', () {
      final map = mapFrom(mapJson(driver: const {'x': 0.5, 'y': 0.5}));

      expect(map.mode, MapMode.canvas);
      expect(map.isGoogle, isFalse);
      expect(map.canRenderGoogle, isFalse);
      expect(map.staticUrl, isNull);
      expect(map.canvas.pickup.x, 0.1);
      expect(map.canvas.driver!.y, 0.5);
    });

    test('decodes a Google Static Maps render', () {
      final map = mapFrom(
        mapJson(
          mode: 'GOOGLE_STATIC',
          staticUrl: 'https://maps.googleapis.com/maps/api/staticmap?size=1x1',
        ),
      );

      expect(map.mode, MapMode.googleStatic);
      expect(map.isGoogle, isTrue);
      expect(map.canRenderGoogle, isTrue);
      expect(map.staticUrl, contains('maps.googleapis.com'));
    });

    test('GOOGLE_STATIC without a URL cannot be rendered as Google', () {
      // Defensive: the backend should never send this pairing, and if it did the
      // client must fall back rather than crash or mislabel the fallback.
      final map = mapFrom(mapJson(mode: 'GOOGLE_STATIC'));

      expect(map.isGoogle, isTrue);
      expect(map.canRenderGoogle, isFalse);
    });
  });

  group('RideMapView', () {
    testWidgets('draws the fallback and labels it as a preview',
        (tester) async {
      await pumpMap(tester, mapFrom(mapJson()));

      expect(find.byKey(const Key('canvas-map')), findsOneWidget);
      expect(find.byKey(const Key('map-badge-preview')), findsOneWidget);
      expect(find.text('Preview map'), findsOneWidget);
      // The fallback must never borrow Google's name.
      expect(find.text('Google Maps'), findsNothing);
      expect(find.byKey(const Key('google-static-map')), findsNothing);
    });

    testWidgets('uses Google only when the backend supplied a Google URL',
        (tester) async {
      await pumpMap(
        tester,
        mapFrom(
          mapJson(
            mode: 'GOOGLE_STATIC',
            staticUrl:
                'https://maps.googleapis.com/maps/api/staticmap?size=1x1',
          ),
        ),
      );

      expect(find.byKey(const Key('google-static-map')), findsOneWidget);
      expect(find.byKey(const Key('map-badge-google')), findsOneWidget);
      expect(find.text('Google Maps'), findsOneWidget);
      expect(find.text('Preview map'), findsNothing);
    });

    testWidgets('names the pickup and destination it is drawing',
        (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: buildTheme(Brightness.light),
          home: Scaffold(
            body: RideMapView(
              map: mapFrom(mapJson()),
              pickupLabel: 'MUJ — Main Gate',
              dropoffLabel: 'Vaishali Nagar',
            ),
          ),
        ),
      );

      expect(find.text('MUJ — Main Gate'), findsOneWidget);
      expect(find.text('Vaishali Nagar'), findsOneWidget);
    });

    testWidgets('shows a driver marker only when there is a position',
        (tester) async {
      await pumpMap(tester, mapFrom(mapJson()));
      expect(find.text('Driver'), findsNothing);

      await pumpMap(
        tester,
        mapFrom(mapJson(driver: const {'x': 0.4, 'y': 0.6})),
      );
      expect(find.text('Driver'), findsOneWidget);
    });
  });

  group('Student ride screen', () {
    testWidgets('leads with the map from the tracking feed', (tester) async {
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
        ..stubTrack(_rideId, state: 'IN_PROGRESS', leg: 'TRIP', trail: [
          pingJson(latitude: '26.870000', longitude: '75.640000'),
        ])
        ..on('GET', '/sos/', body: <Map<String, dynamic>>[])
        ..on('GET', '/payments/', body: <Map<String, dynamic>>[]);

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      expect(find.byKey(const Key('ride-map')), findsOneWidget);
      expect(find.byKey(const Key('canvas-map')), findsOneWidget);
    });

    testWidgets('shows the ETA and remaining distance the server calculated',
        (tester) async {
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
        ..stubTrack(
          _rideId,
          state: 'IN_PROGRESS',
          leg: 'TRIP',
          etaMinutes: 17,
          distanceRemainingKm: '6.20',
          trail: [pingJson()],
        )
        ..on('GET', '/sos/', body: <Map<String, dynamic>>[])
        ..on('GET', '/payments/', body: <Map<String, dynamic>>[]);

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      await tester.scrollUntilVisible(find.byKey(const Key('eta-value')), 200);
      expect(find.text('17 min'), findsOneWidget);
      expect(find.text('6.20 km'), findsOneWidget);
      // Never claim a traffic-aware estimate.
      expect(find.byKey(const Key('eta-basis-notice')), findsOneWidget);
      expect(find.textContaining('not traffic'), findsOneWidget);
    });

    testWidgets('a completed ride offers payment', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'COMPLETED',
            stateLabel: 'Completed',
            driver: driverJson,
            vehicle: vehicleJson,
            allowedTransitions: const [],
          ),
        )
        ..stubTrack(_rideId, state: 'COMPLETED', leg: null, isTrackable: false)
        ..on('GET', '/sos/', body: <Map<String, dynamic>>[])
        ..on('GET', '/payments/', body: <Map<String, dynamic>>[]);

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      await tester.scrollUntilVisible(
        find.byKey(const Key('pay-for-ride-button')),
        200,
      );
      expect(find.text('Pay ₹259.08'), findsOneWidget);
    });

    testWidgets('an already-paid ride shows a receipt, not another charge',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'COMPLETED',
            stateLabel: 'Completed',
            driver: driverJson,
            vehicle: vehicleJson,
            allowedTransitions: const [],
          ),
        )
        ..stubTrack(_rideId, state: 'COMPLETED', leg: null, isTrackable: false)
        ..on('GET', '/sos/', body: <Map<String, dynamic>>[])
        ..on('GET', '/payments/', body: [
          paymentJson(
            state: 'PAID',
            paidAt: '2026-08-27T12:01:00Z',
            verifiedAt: '2026-08-27T12:01:00Z',
          ),
        ]);

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );

      await tester.scrollUntilVisible(
        find.byKey(const Key('ride-paid-card')),
        200,
      );
      expect(find.textContaining('Paid ₹259.08'), findsOneWidget);
      expect(find.byKey(const Key('pay-for-ride-button')), findsNothing);
    });
  });

  group('Driver ride screen', () {
    testWidgets('sees the same map, from the same feed', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver(activeRides: [])
        ..stubTrack(_rideId, state: 'IN_PROGRESS', leg: 'TRIP', trail: [
          pingJson(latitude: '26.870000', longitude: '75.640000'),
        ]);

      await pumpScreen(
        tester,
        DriverActiveRideScreen(ride: driverTripRide()),
        fake: fake,
      );

      expect(fake.wasCalled('GET', '/rides/$_rideId/track/'), isTrue);
      expect(find.byKey(const Key('ride-map')), findsOneWidget);
    });
  });

  group('Guardian ride screen', () {
    testWidgets('uses the shared tracking source, not its own', (tester) async {
      final fake = FakeHttpClient()
        ..stubTrack(_rideId, state: 'IN_PROGRESS', leg: 'TRIP', trail: [
          pingJson(latitude: '26.868075', longitude: '75.631625'),
        ]);

      await pumpScreen(
        tester,
        GuardianRideScreen(ride: tripRide()),
        fake: fake,
      );

      expect(fake.wasCalled('GET', '/rides/$_rideId/track/'), isTrue);
      expect(find.byKey(const Key('ride-map')), findsOneWidget);
      expect(find.byKey(const Key('map-badge-preview')), findsOneWidget);
    });

    testWidgets('a guardian denied live location gets no map', (tester) async {
      // Phase 3's authorization rule is unchanged: revoking live location must
      // take the map away too, not just the coordinates.
      final fake = FakeHttpClient()
        ..on(
          'GET',
          '/rides/$_rideId/track/',
          body: {
            'detail':
                "You are not permitted to see this student's live location.",
          },
          status: 403,
        );

      await pumpScreen(
        tester,
        GuardianRideScreen(ride: tripRide()),
        fake: fake,
      );

      expect(find.byKey(const Key('guardian-location-denied')), findsOneWidget);
      expect(find.byKey(const Key('ride-map')), findsNothing);
      expect(find.byKey(const Key('canvas-map')), findsNothing);
    });
  });
}
