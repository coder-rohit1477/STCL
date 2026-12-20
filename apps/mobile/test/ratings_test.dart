// A student rates the driver who completed their ride: from history, through
// the rating form, to the stored rating shown back. Driven through the real
// client stack against a scripted HTTP layer.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/features/ratings/models/ride_rating.dart';
import 'package:stcl_mobile/features/ratings/rate_driver_screen.dart';
import 'package:stcl_mobile/features/rides/models/ride.dart';
import 'package:stcl_mobile/features/student/past_ride_screen.dart';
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

  group('RateDriverScreen', () {
    testWidgets('cannot be sent until an overall score is chosen',
        (tester) async {
      useTallSurface(tester);
      await pumpScreen(tester, RateDriverScreen(ride: completedRide()),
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
          tester, RateDriverScreen(ride: completedRide()),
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
      expect(controllers.ratings.ratingFor(_rideId)!.score, 4);
    });

    testWidgets('a double tap sends one rating', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..on('POST', _ratingPath, status: 201, body: ratingJson())
        ..latency = const Duration(milliseconds: 300);
      await pumpScreen(tester, RateDriverScreen(ride: completedRide()),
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
      await pumpScreen(tester, RateDriverScreen(ride: completedRide()),
          fake: fake);

      await tapStar(tester, 'Overall', 3);
      await tester.tap(find.byKey(const Key('submit-rating')));
      await settle(tester);

      expect(find.text(reason), findsOneWidget);
      expect(find.byType(RateDriverScreen), findsOneWidget);
    });

    testWidgets('every star has a spoken label', (tester) async {
      useTallSurface(tester);
      await pumpScreen(tester, RateDriverScreen(ride: completedRide()),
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
      await tester.tap(find.byKey(const Key('open-rate-driver')));
      await tester.pumpAndSettle();
      await tapStar(tester, 'Overall', 4);
      await tester.enterText(
          find.byKey(const Key('rating-comment')), 'Smooth drive');
      await tester.tap(find.byKey(const Key('submit-rating')));
      await tester.pumpAndSettle();

      expect(find.byType(RateDriverScreen), findsNothing);
      expect(find.text('You rated David 4 of 5'), findsOneWidget);
      expect(find.text('“Smooth drive”'), findsOneWidget);
      expect(find.byKey(const Key('open-rate-driver')), findsNothing);
    });

    testWidgets('a rated ride shows the rating and offers no second one',
        (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', _ratingPath,
            body: {'rating': ratingJson(score: 5, comment: 'Great')});
      await pumpScreen(tester, PastRideScreen(ride: completedRide()),
          fake: fake);

      expect(find.text('You rated David 5 of 5'), findsOneWidget);
      expect(find.byKey(const Key('open-rate-driver')), findsNothing);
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

      await tester.tap(find.byKey(const Key('open-rate-driver')));
      await tester.pumpAndSettle();
      await tapStar(tester, 'Overall', 2);
      await tester.tap(find.byKey(const Key('submit-rating')));
      await tester.pumpAndSettle();

      expect(find.byType(RateDriverScreen), findsNothing);
      expect(find.text('You rated David 5 of 5'), findsOneWidget);
      expect(find.byKey(const Key('open-rate-driver')), findsNothing);
    });

    testWidgets('a failed check offers Retry, not a rating form',
        (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', _ratingPath, status: 500, body: {});
      await pumpScreen(tester, PastRideScreen(ride: completedRide()),
          fake: fake);

      expect(find.text('Retry'), findsOneWidget);
      expect(find.byKey(const Key('open-rate-driver')), findsNothing);

      fake.on('GET', _ratingPath, body: {'rating': null});
      await tester.tap(find.text('Retry'));
      await settle(tester);
      expect(find.byKey(const Key('open-rate-driver')), findsOneWidget);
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
}
