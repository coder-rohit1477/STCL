// Rating goes both ways. A student rates the driver who completed their ride
// (from history, through the form, to the stored rating shown back), and a
// driver rates the student they carried. Driven through the real client stack
// against a scripted HTTP layer.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/features/ratings/models/ride_rating.dart';
import 'package:stcl_mobile/features/driver/driver_active_ride_screen.dart';
import 'package:stcl_mobile/features/driver/driver_home.dart';
import 'package:stcl_mobile/features/driver/driver_trip_history_screen.dart';
import 'package:stcl_mobile/shared/feedback.dart';
import 'package:stcl_mobile/features/ratings/rating_card.dart';
import 'package:stcl_mobile/features/ratings/rating_screen.dart';
import 'package:stcl_mobile/features/rides/models/ride.dart';
import 'package:stcl_mobile/features/rides/past_ride_screen.dart';
import 'package:stcl_mobile/features/student/ride_history_screen.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

const _rideId = 'aaaaaaaa-0000-0000-0000-000000000001';
const _ratingPath = '/rides/$_rideId/rating/';

Map<String, dynamic> completedRideJson({String id = _rideId}) => rideJson(
      id: id,
      state: 'COMPLETED',
      stateLabel: 'Completed',
      driver: driverJson,
      vehicle: vehicleJson,
    );

Ride completedRide() => Ride.fromJson(completedRideJson());
RatingSubject driverSubject() => RatingSubject.driverOf(completedRide());

/// The same ride as the driver's API returns it: it names the student.
Ride driversCompletedRide() => Ride.fromJson(rideJson(
      id: _rideId,
      state: 'COMPLETED',
      stateLabel: 'Completed',
      student: studentJson,
      vehicle: vehicleJson,
    ));
const _driverRatingPath = '/driver/rides/$_rideId/rating/';

Map<String, dynamic> ratingJson({
  int score = 4,
  int? punctuality,
  String comment = '',
}) =>
    {
      'id': 'rrrrrrrr-0000-0000-0000-000000000001',
      'score': score,
      'punctuality': punctuality,
      'behaviour': null,
      'safety': null,
      'driving_quality': null,
      'comment': comment,
      'created_at': '2026-12-20T10:00:00Z',
    };

Future<void> tapStar(WidgetTester tester, String label, int star) async {
  await tester.tap(find.byKey(Key('$label-star-$star')));
  await tester.pump();
}

void main() {
  group('RatingDraft', () {
    test('sends unrated aspects as nothing, never null or zero', () {
      const draft = RatingDraft(score: 4, safety: 5, comment: '  Kind.  ');
      expect(draft.toJson(), {'score': 4, 'safety': 5, 'comment': 'Kind.'});
    });

    test('a blank comment is left out', () {
      expect(
          const RatingDraft(score: 3, comment: '   ').toJson(), {'score': 3});
    });
  });

  group('RatingScreen', () {
    testWidgets('cannot be sent until an overall score is chosen',
        (tester) async {
      useTallSurface(tester);
      await pumpScreen(tester, RatingScreen(subject: driverSubject()),
          fake: FakeHttpClient());

      FilledButton submit() =>
          tester.widget<FilledButton>(find.byKey(const Key('submit-rating')));
      expect(submit().onPressed, isNull);
      expect(find.text('Required. Tap a star.'), findsOneWidget);

      await tapStar(tester, 'Overall', 4);
      expect(submit().onPressed, isNotNull);
    });

    testWidgets(
        'sends the score and only the aspects chosen, and names no driver',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..on('POST', _ratingPath,
            status: 201, body: ratingJson(punctuality: 5, comment: 'On time'));
      final controllers = await pumpScreen(
          tester, RatingScreen(subject: driverSubject()),
          fake: fake);

      await tapStar(tester, 'Overall', 4);
      await tapStar(tester, 'Punctuality', 5);
      // Chosen, then cleared by tapping the same star again: stays unrated.
      await tapStar(tester, 'Safety', 2);
      await tapStar(tester, 'Safety', 2);
      await tester.enterText(
          find.byKey(const Key('rating-comment')), 'On time');
      await tester.tap(find.byKey(const Key('submit-rating')));
      await settle(tester);

      expect(fake.calls, ['POST $_ratingPath']);
      expect(fake.bodies.single,
          {'score': 4, 'punctuality': 5, 'comment': 'On time'});
      expect(controllers.ratings.ratingFor(driverSubject())!.score, 4);
    });

    testWidgets('a double tap sends one rating', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..on('POST', _ratingPath, status: 201, body: ratingJson())
        ..latency = const Duration(milliseconds: 300);
      await pumpScreen(tester, RatingScreen(subject: driverSubject()),
          fake: fake);

      await tapStar(tester, 'Overall', 4);
      await tester.tap(find.byKey(const Key('submit-rating')));
      await tester.pump();
      expect(find.text('Sending…'), findsOneWidget);
      await tester.tap(find.byKey(const Key('submit-rating')),
          warnIfMissed: false);
      await tester.pump(const Duration(seconds: 1));
      await settle(tester);

      expect(fake.calls.where((c) => c == 'POST $_ratingPath'), hasLength(1));
    });

    testWidgets('a rejected rating shows the backend\'s reason',
        (tester) async {
      useTallSurface(tester);
      const reason = 'This ride is cancelled. A ride can only be rated once '
          'it has been completed.';
      final fake = FakeHttpClient()
        ..on('POST', _ratingPath, status: 409, body: {'detail': reason})
        // The follow-up check succeeds and finds no rating: the submit's own
        // reason must still be what the student reads.
        ..on('GET', _ratingPath, body: {'rating': null});
      await pumpScreen(tester, RatingScreen(subject: driverSubject()),
          fake: fake);

      await tapStar(tester, 'Overall', 3);
      await tester.tap(find.byKey(const Key('submit-rating')));
      await settle(tester);

      expect(find.text(reason), findsOneWidget);
      expect(find.byType(RatingScreen), findsOneWidget);
    });

    testWidgets('every star has a spoken label', (tester) async {
      useTallSurface(tester);
      await pumpScreen(tester, RatingScreen(subject: driverSubject()),
          fake: FakeHttpClient());
      expect(find.byTooltip('Overall: 4 of 5 stars'), findsOneWidget);
      expect(find.byTooltip('Driving: 1 of 5 stars'), findsOneWidget);
    });
  });

  group('PastRideScreen', () {
    testWidgets('an unrated ride offers rating, then shows it once sent',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..on('GET', _ratingPath, body: {'rating': null})
        ..on('POST', _ratingPath,
            status: 201, body: ratingJson(comment: 'Smooth drive'));
      await pumpScreen(tester, PastRideScreen(ride: completedRide()),
          fake: fake);

      expect(find.text('Rate David Kumar'), findsOneWidget);
      await tester.tap(find.byKey(const Key('open-rating')));
      await tester.pumpAndSettle();
      await tapStar(tester, 'Overall', 4);
      await tester.enterText(
          find.byKey(const Key('rating-comment')), 'Smooth drive');
      await tester.tap(find.byKey(const Key('submit-rating')));
      await tester.pumpAndSettle();

      expect(find.byType(RatingScreen), findsNothing);
      expect(find.text('You rated David 4 of 5'), findsOneWidget);
      expect(find.text('“Smooth drive”'), findsOneWidget);
      expect(find.byKey(const Key('open-rating')), findsNothing);
    });

    testWidgets('a rated ride shows the rating and offers no second one',
        (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', _ratingPath,
            body: {'rating': ratingJson(score: 5, comment: 'Great')});
      await pumpScreen(tester, PastRideScreen(ride: completedRide()),
          fake: fake);

      expect(find.text('You rated David 5 of 5'), findsOneWidget);
      expect(find.byKey(const Key('open-rating')), findsNothing);
    });

    testWidgets(
        'rated already on another device: the form closes on the stored one',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..queue('GET', _ratingPath, [
          (200, {'rating': null}),
          (200, {'rating': ratingJson(score: 5)}),
        ])
        ..on('POST', _ratingPath,
            status: 409, body: {'detail': 'You have already rated this ride.'});
      await pumpScreen(tester, PastRideScreen(ride: completedRide()),
          fake: fake);

      await tester.tap(find.byKey(const Key('open-rating')));
      await tester.pumpAndSettle();
      await tapStar(tester, 'Overall', 2);
      await tester.tap(find.byKey(const Key('submit-rating')));
      await tester.pumpAndSettle();

      expect(find.byType(RatingScreen), findsNothing);
      expect(find.text('You rated David 5 of 5'), findsOneWidget);
      expect(find.byKey(const Key('open-rating')), findsNothing);
    });

    testWidgets('a failed check offers Retry, not a rating form',
        (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', _ratingPath, status: 500, body: {});
      await pumpScreen(tester, PastRideScreen(ride: completedRide()),
          fake: fake);

      expect(find.text('Retry'), findsOneWidget);
      expect(find.byKey(const Key('open-rating')), findsNothing);

      fake.on('GET', _ratingPath, body: {'rating': null});
      await tester.tap(find.text('Retry'));
      await settle(tester);
      expect(find.byKey(const Key('open-rating')), findsOneWidget);
    });
  });

  group('RideHistoryScreen', () {
    testWidgets('a completed ride opens; a cancelled one does not',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(history: [
          completedRideJson(),
          rideJson(
            id: 'bbbbbbbb-0000-0000-0000-000000000002',
            state: 'CANCELLED',
            stateLabel: 'Cancelled',
          ),
        ])
        ..on('GET', _ratingPath, body: {'rating': null});
      final controllers =
          await pumpScreen(tester, const RideHistoryScreen(), fake: fake);
      await controllers.student.refresh();
      await tester.pumpAndSettle();

      await tester.tap(find.text('Cancelled'));
      await tester.pumpAndSettle();
      expect(find.byType(PastRideScreen), findsNothing);

      await tester.tap(find.text('Completed'));
      await tester.pumpAndSettle();
      expect(find.byType(PastRideScreen), findsOneWidget);
      expect(find.text('Rate David Kumar'), findsOneWidget);
    });
  });

  group('A driver rates the student', () {
    testWidgets(
        'a completed ride offers it, with passenger aspects only, and sends '
        'to the driver endpoint', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', _driverRatingPath, body: {'rating': null})
        ..on('POST', _driverRatingPath,
            status: 201,
            body: ratingJson(score: 5, punctuality: 5, comment: 'Ready'));
      await pumpScreen(
          tester, DriverActiveRideScreen(ride: driversCompletedRide()),
          fake: fake);
      await settle(tester);

      expect(find.text('Rate Sarah Sharma'), findsOneWidget);
      expect(find.text('Only the transport office sees it'), findsOneWidget);
      await tester.ensureVisible(find.byKey(const Key('open-rating')));
      await tester.tap(find.byKey(const Key('open-rating')));
      await tester.pumpAndSettle();

      expect(find.text('Rate your passenger'), findsOneWidget);
      expect(find.text('On time'), findsOneWidget);
      expect(find.text('Behaviour'), findsOneWidget);
      expect(find.text('Safety'), findsNothing,
          reason: 'not a passenger aspect');
      expect(find.text('Driving'), findsNothing,
          reason: 'not a passenger aspect');
      expect(find.textContaining('Sarah will not see this'), findsOneWidget);

      await tapStar(tester, 'Overall', 5);
      await tapStar(tester, 'On time', 5);
      await tester.enterText(find.byKey(const Key('rating-comment')), 'Ready');
      await tester.tap(find.byKey(const Key('submit-rating')));
      await tester.pumpAndSettle();

      expect(fake.calls.where((c) => c == 'POST $_driverRatingPath'),
          hasLength(1));
      expect(
          fake.bodies.last, {'score': 5, 'punctuality': 5, 'comment': 'Ready'});
      expect(fake.calls, isNot(contains('POST $_ratingPath')));
      expect(find.text('You rated Sarah 5 of 5'), findsOneWidget);
    });

    testWidgets('a ride still under way offers no rating', (tester) async {
      final fake = FakeHttpClient()..stubDriver();
      await pumpScreen(
        tester,
        DriverActiveRideScreen(
          ride: Ride.fromJson(rideJson(
            id: _rideId,
            state: 'IN_PROGRESS',
            stateLabel: 'In progress',
            student: studentJson,
            vehicle: vehicleJson,
            allowedTransitions: const ['COMPLETED'],
          )),
        ),
        fake: fake,
      );
      expect(find.byType(RatingCard), findsNothing);
      expect(fake.calls, isNot(contains('GET $_driverRatingPath')));
    });

    test('the two directions are remembered apart', () {
      final asStudent = RatingSubject.driverOf(completedRide());
      final asDriver = RatingSubject.studentOf(driversCompletedRide());
      expect(asStudent.path, isNot(asDriver.path));
      expect(asStudent.isDriver, isTrue);
      expect(asDriver.isDriver, isFalse);
    });
  });

  group('History hint', () {
    Future<Controllers> pumpHistory(
        WidgetTester tester, FakeHttpClient fake) async {
      final controllers =
          await pumpScreen(tester, const RideHistoryScreen(), fake: fake);
      await controllers.student.refresh();
      await tester.pumpAndSettle();
      return controllers;
    }

    testWidgets('an unrated completed ride says "Rate", with no rating call',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
            history: [completedRideJson()..['my_rating_score'] = null]);
      await pumpHistory(tester, fake);

      expect(find.byKey(const Key('rate-hint-$_rideId')), findsOneWidget);
      expect(fake.calls.where((c) => c.contains('/rating/')), isEmpty,
          reason: 'the history row carries the score: no request per ride');
    });

    testWidgets('a rated one shows the score instead', (tester) async {
      final semantics = tester.ensureSemantics();
      final fake = FakeHttpClient()
        ..stubStudent(history: [completedRideJson()..['my_rating_score'] = 4]);
      await pumpHistory(tester, fake);

      expect(find.byKey(const Key('rated-$_rideId')), findsOneWidget);
      expect(find.byKey(const Key('rate-hint-$_rideId')), findsNothing);
      expect(find.bySemanticsLabel(RegExp('You rated this ride 4 of 5')),
          findsOneWidget);
      semantics.dispose();
    });

    testWidgets('a cancelled ride has no hint', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(history: [
          rideJson(id: _rideId, state: 'CANCELLED', stateLabel: 'Cancelled'),
        ]);
      await pumpHistory(tester, fake);
      expect(find.byKey(const Key('rate-hint-$_rideId')), findsNothing);
      expect(find.byKey(const Key('rated-$_rideId')), findsNothing);
    });

    testWidgets('rating a ride updates its hint without reloading history',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..stubStudent(
            history: [completedRideJson()..['my_rating_score'] = null])
        ..on('GET', _ratingPath, body: {'rating': null})
        ..on('POST', _ratingPath, status: 201, body: ratingJson(score: 3));
      await pumpHistory(tester, fake);
      final historyLoads = fake.calls.where((c) => c == 'GET /rides/').length;

      await tester.tap(find.text('Completed'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('open-rating')));
      await tester.pumpAndSettle();
      await tapStar(tester, 'Overall', 3);
      await tester.tap(find.byKey(const Key('submit-rating')));
      await tester.pumpAndSettle();
      await tester.pageBack();
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('rated-$_rideId')), findsOneWidget);
      expect(find.byKey(const Key('rate-hint-$_rideId')), findsNothing);
      expect(fake.calls.where((c) => c == 'GET /rides/').length, historyLoads);
    });
  });

  group('Driver trip history', () {
    const cancelledId = 'bbbbbbbb-0000-0000-0000-000000000002';
    Map<String, dynamic> tripJson({int? score}) => rideJson(
          id: _rideId,
          state: 'COMPLETED',
          stateLabel: 'Completed',
          student: studentJson,
          vehicle: vehicleJson,
        )..['my_rating_score'] = score;
    final cancelledTrip = rideJson(
      id: cancelledId,
      state: 'CANCELLED',
      stateLabel: 'Cancelled',
      student: studentJson,
    );

    testWidgets('home opens it; it is fetched only then', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/driver/rides/history/', body: [tripJson()]);
      await pumpScreen(tester, const Scaffold(body: DriverHome()), fake: fake);
      await settle(tester);
      expect(fake.calls, isNot(contains('GET /driver/rides/history/')),
          reason: 'the polling home screen must not fetch history');

      await tester
          .ensureVisible(find.byKey(const Key('open-trip-history-tile')));
      await tester.tap(find.byKey(const Key('open-trip-history-tile')));
      await tester.pumpAndSettle();

      expect(find.text('Trip history'), findsWidgets);
      expect(fake.calls.where((c) => c == 'GET /driver/rides/history/'),
          hasLength(1));
      expect(find.text('Sarah Sharma'), findsOneWidget);
    });

    testWidgets('unrated says Rate, rated shows the score, cancelled neither',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/driver/rides/history/', body: [
          tripJson(score: null),
          cancelledTrip,
        ]);
      await pumpScreen(tester, const DriverTripHistoryScreen(), fake: fake);
      await settle(tester);

      expect(find.byKey(const Key('rate-hint-$_rideId')), findsOneWidget);
      expect(find.byKey(const Key('rate-hint-$cancelledId')), findsNothing);
      expect(find.byKey(const Key('rated-$cancelledId')), findsNothing);
      expect(fake.calls.where((c) => c.contains('/rating/')), isEmpty,
          reason: 'the history row carries the score');

      await tester.tap(find.text('Cancelled'));
      await tester.pumpAndSettle();
      expect(find.byType(PastRideScreen), findsNothing);
    });

    testWidgets('a rated trip shows the score', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/driver/rides/history/', body: [tripJson(score: 4)]);
      await pumpScreen(tester, const DriverTripHistoryScreen(), fake: fake);
      await settle(tester);
      expect(find.byKey(const Key('rated-$_rideId')), findsOneWidget);
      expect(find.byKey(const Key('rate-hint-$_rideId')), findsNothing);
    });

    testWidgets(
        'a skipped passenger can be rated later, and the row updates '
        'without reloading', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/driver/rides/history/', body: [tripJson()])
        ..on('GET', _driverRatingPath, body: {'rating': null})
        ..on('POST', _driverRatingPath,
            status: 201, body: ratingJson(score: 3));
      await pumpScreen(tester, const DriverTripHistoryScreen(), fake: fake);
      await settle(tester);

      await tester.tap(find.text('Completed'));
      await tester.pumpAndSettle();
      expect(find.text('Past ride'), findsOneWidget);
      expect(find.text('MUJ2427010101'), findsOneWidget);
      expect(find.text('Rate Sarah Sharma'), findsOneWidget);
      await tester.tap(find.byKey(const Key('open-rating')));
      await tester.pumpAndSettle();
      expect(find.text('Rate your passenger'), findsOneWidget);
      await tapStar(tester, 'Overall', 3);
      await tester.tap(find.byKey(const Key('submit-rating')));
      await tester.pumpAndSettle();
      expect(find.text('You rated Sarah 3 of 5'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('rated-$_rideId')), findsOneWidget);
      expect(fake.calls.where((c) => c == 'GET /driver/rides/history/'),
          hasLength(1));
      expect(fake.calls, contains('POST $_driverRatingPath'));
      expect(fake.calls, isNot(contains('POST $_ratingPath')));
    });

    testWidgets('a failed load says why', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/driver/rides/history/',
            status: 500, body: {'detail': 'Server error.'});
      await pumpScreen(tester, const DriverTripHistoryScreen(), fake: fake);
      await settle(tester);
      expect(find.byType(ErrorPanel), findsOneWidget);
    });

    testWidgets('no trips yet says so', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/driver/rides/history/', body: <Object>[]);
      await pumpScreen(tester, const DriverTripHistoryScreen(), fake: fake);
      await settle(tester);
      expect(find.text('No trips yet'), findsOneWidget);
    });
  });
}
