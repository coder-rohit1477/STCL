// Phase 3 clients: the SOS button, the guardian's read-only view, and the
// notification inbox. All driven through the real client stack against a
// scripted HTTP layer.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/core/domain/generated.dart';
import 'package:stcl_mobile/features/guardian/guardian_home.dart';
import 'package:stcl_mobile/features/guardian/guardian_ride_screen.dart';
import 'package:stcl_mobile/features/notifications/notifications_screen.dart';
import 'package:stcl_mobile/features/rides/models/ride.dart';
import 'package:stcl_mobile/features/safety/models/sos.dart';
import 'package:stcl_mobile/features/student/ride_details_screen.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

const _rideId = 'aaaaaaaa-0000-0000-0000-000000000001';
const _sosId = 'ssssssss-0000-0000-0000-000000000001';

Map<String, dynamic> sosJson({
  String state = 'TRIGGERED',
  String stateLabel = 'Triggered',
  bool isOpen = true,
  String? rideId = _rideId,
  String? rideState = 'IN_PROGRESS',
  List<Map<String, dynamic>> alerts = const [],
  String? acknowledgedByName,
}) =>
    {
      'id': _sosId,
      'state': state,
      'state_label': stateLabel,
      'is_open': isOpen,
      'allowed_transitions': isOpen ? ['ACKNOWLEDGED', 'RESOLVED'] : <String>[],
      'triggered_at': '2026-08-27T16:00:00Z',
      'latitude': '26.838500',
      'longitude': '75.552000',
      'note': '',
      'raised_by_name': 'Sarah Sharma',
      'raised_by_phone': '+919000000101',
      'student_name': 'Sarah Sharma',
      'university_id': 'MUJ2427010101',
      'ride_id': rideId,
      'ride_state': rideState,
      'dropoff_address': 'Vaishali Nagar',
      'acknowledged_by_name': acknowledgedByName,
      'acknowledged_at':
          acknowledgedByName == null ? null : '2026-08-27T16:02:00Z',
      'resolved_at': isOpen ? null : '2026-08-27T16:05:00Z',
      'alert_count': alerts.length,
      'alerts': alerts,
    };

Map<String, dynamic> alertJson({
  String name = 'Meera Sharma',
  String kind = 'GUARDIAN',
  String channel = 'PUSH',
}) =>
    {
      'recipient_name': name,
      'recipient_kind': kind,
      'channel': channel,
      'delivered': false,
      'delivered_at': null,
      'failure_reason':
          'No delivery channel is integrated in this prototype phase.',
    };

Map<String, dynamic> notificationJson({
  String id = 'nnnnnnnn-0000-0000-0000-000000000001',
  String kind = 'RIDE_UPDATE',
  String kindLabel = 'Ride update',
  String title = 'Driver on the way',
  String body = 'David is heading to MUJ Gate 1.',
  bool isRead = false,
}) =>
    {
      'id': id,
      'kind': kind,
      'kind_label': kindLabel,
      'title': title,
      'body': body,
      'ride_id': _rideId,
      'is_read': isRead,
      'read_at': isRead ? '2026-08-27T16:10:00Z' : null,
      'pushed_at': null,
      'created_at': '2026-08-27T16:00:00Z',
    };

Map<String, dynamic> guardianStudentJson({
  bool canViewLiveLocation = true,
  bool receivesSos = true,
}) =>
    {
      'id': 'gggggggg-0000-0000-0000-000000000001',
      'student_id': 'tttttttt-0000-0000-0000-000000000001',
      'full_name': 'Sarah Sharma',
      'university_id': 'MUJ2427010101',
      'relationship': 'Mother',
      'can_view_live_location': canViewLiveLocation,
      'receives_ride_notifications': true,
      'receives_sos_alerts': receivesSos,
      'authorised_at': '2026-08-27T15:00:00Z',
    };

Map<String, dynamic> trackJson({
  String state = 'IN_PROGRESS',
  String? leg = 'TRIP',
  List<Map<String, dynamic>> trail = const [],
}) =>
    {
      'ride_id': _rideId,
      'state': state,
      'state_label': state == 'IN_PROGRESS' ? 'In progress' : state,
      'has_arrived': false,
      'is_trackable': leg != null,
      'leg': leg,
      'leg_progress': 0.5,
      'latest': trail.isEmpty ? null : trail.last,
      'trail': trail,
      'distance_remaining_km': trail.isEmpty ? null : '8.40',
      'eta_minutes': trail.isEmpty ? null : 23,
      'eta_basis': 'ESTIMATE_FIXED_SPEED',
      'route_distance_km': '19.09',
      'map': mapJson(
        driver: trail.isEmpty ? null : const {'x': 0.5, 'y': 0.5},
        trail: [
          for (var index = 0; index < trail.length; index++)
            {'x': 0.2 + index * 0.1, 'y': 0.3 + index * 0.05},
        ],
      ),
      'updated_at': '2026-08-27T16:00:00Z',
    };

void main() {
  group('SosButton on the student ride screen', () {
    Future<Controllers> pumpRide(
      WidgetTester tester,
      FakeHttpClient fake,
    ) async {
      fake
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
        ..on('GET', '/rides/$_rideId/track/',
            body: trackJson(trail: [pingJson()]))
        ..on('GET', '/sos/', body: <Map<String, dynamic>>[]);
      return pumpScreen(
        tester,
        const RideDetailsScreen(rideId: _rideId),
        fake: fake,
      );
    }

    testWidgets('the button is present on a live ride', (tester) async {
      final fake = FakeHttpClient();
      await pumpRide(tester, fake);

      await tester.scrollUntilVisible(find.byKey(const Key('sos-button')), 200);
      await settle(tester);

      expect(find.byKey(const Key('sos-button')), findsOneWidget);
      expect(find.text('EMERGENCY SOS'), findsOneWidget);
    });

    testWidgets('it asks for confirmation before sending', (tester) async {
      final fake = FakeHttpClient();
      await pumpRide(tester, fake);
      await tester.scrollUntilVisible(find.byKey(const Key('sos-button')), 200);
      await settle(tester);

      await tester.tap(find.byKey(const Key('sos-button')));
      await tester.pumpAndSettle();

      expect(find.text('Send an emergency alert?'), findsOneWidget);
      // Nothing sent until confirmed.
      expect(fake.wasCalled('POST', '/sos/trigger/'), isFalse);

      await tester.tap(find.text('Cancel'));
      await settle(tester);
      expect(fake.wasCalled('POST', '/sos/trigger/'), isFalse);
    });

    testWidgets('confirming posts to the backend with the tracked position', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..on(
          'POST',
          '/sos/trigger/',
          body: sosJson(
            alerts: [
              alertJson(kind: 'EMERGENCY_CONTACT', channel: 'SMS'),
              alertJson(),
              alertJson(name: 'Asha Menon', kind: 'ADMIN'),
            ],
          ),
          status: 201,
        );
      await pumpRide(tester, fake);
      await tester.scrollUntilVisible(find.byKey(const Key('sos-button')), 200);
      await settle(tester);

      await tester.tap(find.byKey(const Key('sos-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-sos')));
      await tester.pumpAndSettle();

      expect(fake.wasCalled('POST', '/sos/trigger/'), isTrue);
      final sent = fake.bodies.last;
      // The tracked position, not the pickup fallback.
      expect(sent['latitude'], '26.840000');
      expect(sent['attach_active_ride'], isTrue);

      // The confirmation lists who the backend actually alerted.
      expect(find.byKey(const Key('sos-sent-dialog')), findsOneWidget);
      expect(find.textContaining('Meera Sharma'), findsWidgets);
      expect(find.textContaining('Asha Menon'), findsOneWidget);
      expect(find.textContaining('No SMS or call is actually placed'),
          findsOneWidget);
    });

    testWidgets('an open alert replaces the button', (tester) async {
      final fake = FakeHttpClient();
      final controllers = await pumpRide(tester, fake);

      // The backend reports an alert already open for this student.
      fake.on('GET', '/sos/', body: [sosJson()]);
      await controllers.sos.refresh();
      await settle(tester);

      await tester.scrollUntilVisible(
        find.byKey(const Key('open-sos-card')),
        200,
      );
      await settle(tester);

      expect(find.byKey(const Key('open-sos-card')), findsOneWidget);
      expect(find.byKey(const Key('sos-button')), findsNothing);
      expect(find.byKey(const Key('stand-down-sos')), findsOneWidget);
    });

    testWidgets('the student can stand their own alert down', (tester) async {
      final fake = FakeHttpClient()
        ..on(
          'POST',
          '/sos/$_sosId/resolve/',
          body:
              sosJson(state: 'RESOLVED', stateLabel: 'Resolved', isOpen: false),
        );
      final controllers = await pumpRide(tester, fake);

      fake.on('GET', '/sos/', body: [sosJson()]);
      await controllers.sos.refresh();
      await settle(tester);
      await tester.scrollUntilVisible(
        find.byKey(const Key('stand-down-sos')),
        200,
      );
      await settle(tester);

      await tester.tap(find.byKey(const Key('stand-down-sos')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/sos/$_sosId/resolve/'), isTrue);
    });

    testWidgets('a rejected alert shows the backend reason', (tester) async {
      final fake = FakeHttpClient()
        ..on(
          'POST',
          '/sos/trigger/',
          body: {'detail': 'No student profile is attached to this account.'},
          status: 403,
        );
      await pumpRide(tester, fake);
      await tester.scrollUntilVisible(find.byKey(const Key('sos-button')), 200);
      await settle(tester);

      await tester.tap(find.byKey(const Key('sos-button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-sos')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('sos-sent-dialog')), findsNothing);
      expect(find.textContaining('No student profile'), findsWidgets);
    });
  });

  group('SosEvent model', () {
    test('decodes an alert with its delivery trail', () {
      final event = SosEvent.fromJson(
        sosJson(alerts: [alertJson(), alertJson(kind: 'ADMIN')]),
      );

      expect(event.state, SosState.triggered);
      expect(event.isOpen, isTrue);
      expect(event.isDuringRide, isTrue);
      expect(event.rideState, RideState.inProgress);
      expect(event.coordinates, '26.838500, 75.552000');
      expect(event.alerts, hasLength(2));
      expect(event.alerts.first.describeKind, 'Guardian');
      expect(event.alerts.first.delivered, isFalse);
    });

    test('decodes an alert raised outside a ride', () {
      final event = SosEvent.fromJson(sosJson(rideId: null, rideState: null));
      expect(event.isDuringRide, isFalse);
      expect(event.rideState, isNull);
    });

    test('decodes a resolved alert', () {
      final event = SosEvent.fromJson(
        sosJson(state: 'RESOLVED', stateLabel: 'Resolved', isOpen: false),
      );
      expect(event.state, SosState.resolved);
      expect(event.isOpen, isFalse);
      expect(event.resolvedAt, isNotNull);
    });
  });

  group('GuardianHome', () {
    testWidgets('shows the students and their active ride', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/guardian/students/', body: [guardianStudentJson()])
        ..on(
          'GET',
          '/guardian/rides/active/',
          body: [
            rideJson(
              state: 'IN_PROGRESS',
              stateLabel: 'In progress',
              driver: driverJson,
              vehicle: vehicleJson,
              student: studentJson,
              isTrackable: true,
            ),
          ],
        );

      await pumpScreen(tester, const _GuardianScaffold(), fake: fake);

      expect(find.text('Following 1 student'), findsOneWidget);
      expect(find.text('Happening now'), findsOneWidget);
      expect(
          find.byKey(const Key('guardian-active-ride-card')), findsOneWidget);
      expect(find.text('In progress'), findsOneWidget);
      expect(find.text('David Kumar'), findsWidgets);
    });

    testWidgets('shows the permissions the student granted', (tester) async {
      final fake = FakeHttpClient()
        ..on(
          'GET',
          '/guardian/students/',
          body: [guardianStudentJson(canViewLiveLocation: false)],
        )
        ..on('GET', '/guardian/rides/active/', body: <Map<String, dynamic>>[]);

      await pumpScreen(tester, const _GuardianScaffold(), fake: fake);

      expect(find.text('Live location'), findsOneWidget);
      expect(find.text('Ride updates'), findsOneWidget);
      expect(find.text('SOS alerts'), findsOneWidget);
    });

    testWidgets('explains itself when nobody has added the guardian', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..on('GET', '/guardian/students/', body: <Map<String, dynamic>>[])
        ..on('GET', '/guardian/rides/active/', body: <Map<String, dynamic>>[]);

      await pumpScreen(tester, const _GuardianScaffold(), fake: fake);

      expect(find.text('Nobody has added you yet'), findsOneWidget);
      expect(find.text('No students yet'), findsOneWidget);
    });

    testWidgets('says so when there is no ride under way', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/guardian/students/', body: [guardianStudentJson()])
        ..on('GET', '/guardian/rides/active/', body: <Map<String, dynamic>>[]);

      await pumpScreen(tester, const _GuardianScaffold(), fake: fake);

      expect(find.byKey(const Key('guardian-no-active-rides')), findsOneWidget);
      expect(find.text('No rides under way right now.'), findsOneWidget);
    });

    testWidgets('states plainly that access is read-only', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/guardian/students/', body: [guardianStudentJson()])
        ..on('GET', '/guardian/rides/active/', body: <Map<String, dynamic>>[]);

      await pumpScreen(tester, const _GuardianScaffold(), fake: fake);

      expect(find.textContaining('read-only access'), findsOneWidget);
    });
  });

  group('GuardianRideScreen', () {
    Ride activeRide() => Ride.fromJson(
          rideJson(
            state: 'IN_PROGRESS',
            stateLabel: 'In progress',
            driver: driverJson,
            vehicle: vehicleJson,
            student: studentJson,
            isTrackable: true,
          ),
        );

    testWidgets('shows the ride state and the driver location', (tester) async {
      final fake = FakeHttpClient()
        ..on(
          'GET',
          '/rides/$_rideId/track/',
          body: trackJson(
            trail: [pingJson(latitude: '26.868075', longitude: '75.631625')],
          ),
        );

      await pumpScreen(
        tester,
        GuardianRideScreen(ride: activeRide()),
        fake: fake,
      );

      expect(fake.wasCalled('GET', '/rides/$_rideId/track/'), isTrue);
      expect(find.byKey(const Key('guardian-ride-state')), findsOneWidget);
      expect(find.byKey(const Key('live-tracking-card')), findsOneWidget);
      expect(find.text('26.868075, 75.631625'), findsOneWidget);
      expect(find.text('8.40 km'), findsOneWidget);
      // The guardian's map is the same widget the student sees, from the same
      // feed — and it pushes the driver card below the fold.
      expect(find.byKey(const Key('ride-map')), findsOneWidget);
      await tester.scrollUntilVisible(
        find.byKey(const Key('guardian-driver-card')),
        200,
      );
      expect(find.byKey(const Key('guardian-driver-card')), findsOneWidget);
    });

    testWidgets('explains when the student turned live location off', (
      tester,
    ) async {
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
        GuardianRideScreen(ride: activeRide()),
        fake: fake,
      );

      expect(find.byKey(const Key('guardian-location-denied')), findsOneWidget);
      expect(find.text('Live location is off'), findsOneWidget);
      expect(find.byKey(const Key('live-tracking-card')), findsNothing);
      // Ride detail is still shown — only tracking was withheld.
      expect(find.byKey(const Key('guardian-driver-card')), findsOneWidget);
    });

    testWidgets('offers no control that changes the ride', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/$_rideId/track/',
            body: trackJson(trail: [pingJson()]));

      await pumpScreen(
        tester,
        GuardianRideScreen(ride: activeRide()),
        fake: fake,
      );

      for (final label in [
        'Cancel ride',
        'Start trip',
        'Complete trip',
        "I'm on my way",
        'EMERGENCY SOS',
      ]) {
        expect(find.text(label), findsNothing, reason: label);
      }

      // The read-only disclaimer is the footer of a scrolling list.
      await tester.scrollUntilVisible(
        find.textContaining('read-only'),
        200,
      );
      await settle(tester);
      expect(find.textContaining('read-only'), findsOneWidget);
    });
  });

  group('NotificationsScreen', () {
    testWidgets('lists notifications with unread markers', (tester) async {
      final fake = FakeHttpClient()
        ..on(
          'GET',
          '/notifications/',
          body: [
            notificationJson(),
            notificationJson(
              id: 'nnnnnnnn-0000-0000-0000-000000000002',
              title: 'Driver assigned',
              isRead: true,
            ),
          ],
        )
        ..on('GET', '/notifications/unread-count/', body: {'unread': 1});

      await pumpScreen(tester, const NotificationsScreen(), fake: fake);

      expect(find.text('Driver on the way'), findsOneWidget);
      expect(find.text('Driver assigned'), findsOneWidget);
      expect(find.byKey(const Key('unread-dot')), findsOneWidget);
      expect(find.byKey(const Key('mark-all-read')), findsOneWidget);
    });

    testWidgets('says push is not part of this phase', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/notifications/', body: [notificationJson()])
        ..on('GET', '/notifications/unread-count/', body: {'unread': 1});

      await pumpScreen(tester, const NotificationsScreen(), fake: fake);

      expect(
        find.textContaining('Push notifications are not part of this'),
        findsOneWidget,
      );
    });

    testWidgets('an emergency notification stands out', (tester) async {
      final fake = FakeHttpClient()
        ..on(
          'GET',
          '/notifications/',
          body: [
            notificationJson(
              kind: 'SOS',
              kindLabel: 'Emergency',
              title: 'Emergency alert',
              body: 'Sarah triggered an emergency alert.',
            ),
          ],
        )
        ..on('GET', '/notifications/unread-count/', body: {'unread': 1});

      await pumpScreen(tester, const NotificationsScreen(), fake: fake);

      expect(find.text('Emergency alert'), findsOneWidget);
      expect(find.byIcon(Icons.sos_rounded), findsOneWidget);
    });

    testWidgets('tapping an unread notification marks it read', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/notifications/', body: [notificationJson()])
        ..on('GET', '/notifications/unread-count/', body: {'unread': 1})
        ..on(
          'POST',
          '/notifications/nnnnnnnn-0000-0000-0000-000000000001/read/',
          body: notificationJson(isRead: true),
        );

      await pumpScreen(tester, const NotificationsScreen(), fake: fake);
      await tester.tap(find.text('Driver on the way'));
      await settle(tester);

      expect(
        fake.wasCalled(
          'POST',
          '/notifications/nnnnnnnn-0000-0000-0000-000000000001/read/',
        ),
        isTrue,
      );
    });

    testWidgets('mark all read calls the backend', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/notifications/', body: [notificationJson()])
        ..on('GET', '/notifications/unread-count/', body: {'unread': 1})
        ..on('POST', '/notifications/read-all/', body: {'marked': 1});

      await pumpScreen(tester, const NotificationsScreen(), fake: fake);
      await tester.tap(find.byKey(const Key('mark-all-read')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/notifications/read-all/'), isTrue);
    });

    testWidgets('shows an empty state', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/notifications/', body: <Map<String, dynamic>>[])
        ..on('GET', '/notifications/unread-count/', body: {'unread': 0});

      await pumpScreen(tester, const NotificationsScreen(), fake: fake);

      expect(find.text('Nothing yet'), findsOneWidget);
      expect(find.byKey(const Key('mark-all-read')), findsNothing);
    });
  });
}

/// GuardianHome reads Session for its greeting; wrap it in a Scaffold.
class _GuardianScaffold extends StatelessWidget {
  const _GuardianScaffold();

  @override
  Widget build(BuildContext context) => const Scaffold(body: GuardianHome());
}
