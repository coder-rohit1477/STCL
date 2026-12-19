// The driver's commute screens: cab, morning run, roster and ratings.
//
// Fixtures are the real responses of the four `/driver/...` commute endpoints
// for two demo drivers: Deepak, who runs a full cab, and David, who has none.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/features/driver/commute/driver_commute_screen.dart';
import 'package:stcl_mobile/features/driver/commute/driver_ratings_screen.dart';
import 'package:stcl_mobile/features/driver/commute/models/driver_commute.dart';
import 'package:stcl_mobile/features/driver/driver_home.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

Map<String, dynamic> dashboardJson({bool withCab = true}) => {
      'driver': {
        'full_name': 'Deepak Yadav',
        'licence_number': 'RJ14-2026-3004',
        'verification_state': 'VERIFIED',
        'verification_state_label': 'Verified',
        'is_online': true,
      },
      'cab': withCab
          ? {
              'label': 'Cab 02',
              'registration_number': 'RJ14-PA-3004',
              'make': 'Mahindra',
              'model': 'Marazzo',
              'colour': 'Blue',
              'occupied_seats': 8,
              'seat_capacity': 8,
              'cluster': {'name': 'Vaishali Nagar', 'diameter_km': '1.49'},
            }
          : null,
      'performance': {
        'average_rating': '3.67',
        'ratings_count': 3,
        'performance_points': 73,
        'completed_rides_count': 3,
      },
    };

const _stops = [
  ('Pooja Tiwari', 'MUJ2427020014', '0.00'),
  ('Riya Malhotra', 'MUJ2427020010', '0.51'),
  ('Arjun Mehta', 'MUJ2427020003', '0.62'),
];

Map<String, dynamic> routeJson({bool withCab = true}) => withCab
    ? {
        'cab': {'label': 'Cab 02', 'occupied_seats': 8, 'seat_capacity': 8},
        'cluster': {'name': 'Vaishali Nagar', 'diameter_km': '1.49'},
        'total_route_km': '4.07',
        // Deliberately out of order: the client sorts by pickup sequence.
        'stops': [
          for (final i in [2, 0, 1])
            {
              'pickup_sequence': i + 1,
              'full_name': _stops[i].$1,
              'pickup_address': 'Vaishali Nagar, Jaipur',
              'leg_distance_km': _stops[i].$3,
            },
        ],
      }
    : {'cab': null, 'cluster': null, 'total_route_km': null, 'stops': []};

List<Map<String, dynamic>> rosterJson({bool withCab = true}) => withCab
    ? [
        for (final (i, stop) in _stops.indexed)
          {
            'full_name': stop.$1,
            'university_id': stop.$2,
            'pickup_sequence': i + 1,
            'pickup_address': 'Vaishali Nagar, Jaipur',
            'distance_from_centre_km': '0.70',
            'leg_distance_km': stop.$3,
          },
      ]
    : [];

Map<String, dynamic> performanceJson({bool rated = true}) => rated
    ? {
        'average_rating': '4.33',
        'ratings_count': 3,
        'performance_points': 87,
        'completed_rides_count': 3,
        'categories': {
          'punctuality': '4.67',
          'behaviour': '4.33',
          'safety': '4.67',
          'driving_quality': null,
        },
        'score_distribution': {'5': 1, '4': 2, '3': 0, '2': 0, '1': 0},
        'recent_comments': [
          {
            'comment': 'Good trip, slightly long route.',
            'score': 4,
            'created_at': '2026-12-19T22:14:18.862640+05:30',
          },
          {
            'comment': 'Reached the gate before I did.',
            'score': 5,
            'created_at': '2026-12-19T22:14:18.847332+05:30',
          },
        ],
      }
    : {
        'average_rating': null,
        'ratings_count': 0,
        'performance_points': 0,
        'completed_rides_count': 0,
        'categories': {
          'punctuality': null,
          'behaviour': null,
          'safety': null,
          'driving_quality': null,
        },
        'score_distribution': {'5': 0, '4': 0, '3': 0, '2': 0, '1': 0},
        'recent_comments': [],
      };

void stubCommute(FakeHttpClient fake, {bool withCab = true}) {
  fake.on('GET', '/driver/dashboard/', body: dashboardJson(withCab: withCab));
  fake.on('GET', '/driver/route/', body: routeJson(withCab: withCab));
  fake.on('GET', '/driver/roster/', body: rosterJson(withCab: withCab));
}

void main() {
  group('commute models', () {
    test('a cab parses with its vehicle and pickup area', () {
      final dashboard = DriverCommuteDashboard.fromJson(dashboardJson());
      final cab = dashboard.cab!;
      expect(cab.label, 'Cab 02');
      expect(cab.vehicle, 'Blue Mahindra Marazzo');
      expect(cab.areaName, 'Vaishali Nagar');
      expect(cab.isFull, isTrue);
      expect(dashboard.summary.averageRating, '3.67');
    });

    test('no cab is a null cab, not an error', () {
      final dashboard =
          DriverCommuteDashboard.fromJson(dashboardJson(withCab: false));
      expect(dashboard.cab, isNull);
      expect(dashboard.fullName, 'Deepak Yadav');
    });

    test('stops are sorted by pickup sequence and joined to the roster', () {
      final route = CommuteRoute.fromJson(routeJson()).withRoster(rosterJson());
      expect(route.stops.map((s) => s.fullName),
          ['Pooja Tiwari', 'Riya Malhotra', 'Arjun Mehta']);
      expect(route.stops.map((s) => s.universityId),
          ['MUJ2427020014', 'MUJ2427020010', 'MUJ2427020003']);
      expect(route.totalKm, '4.07');
    });

    test('a stop the roster does not list keeps a blank id, not a wrong one',
        () {
      final route =
          CommuteRoute.fromJson(routeJson()).withRoster([rosterJson().first]);
      expect(route.stops.map((s) => s.universityId), ['MUJ2427020014', '', '']);
    });

    test('an unrated aspect stays null rather than becoming zero', () {
      final performance = DriverPerformance.fromJson(performanceJson());
      expect(performance.categories.map((c) => c.average),
          ['4.67', '4.33', '4.67', null]);
      expect(performance.distribution, {5: 1, 4: 2, 3: 0, 2: 0, 1: 0});
      expect(performance.comments, hasLength(2));
    });
  });

  group('DriverCommuteScreen', () {
    testWidgets('shows the cab, seats and the morning run in pickup order',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient();
      stubCommute(fake);

      await pumpScreen(tester, const DriverCommuteScreen(), fake: fake);

      expect(find.text('Cab 02'), findsOneWidget);
      expect(find.text('RJ14-PA-3004'), findsOneWidget);
      expect(find.text('Blue Mahindra Marazzo'), findsOneWidget);
      expect(find.text('Vaishali Nagar'), findsOneWidget);
      expect(find.text('8 / 8 filled'), findsOneWidget);
      expect(find.text('4.07 km of pickups'), findsOneWidget);

      // Stops render top to bottom in pickup order, whatever order they came.
      final y = [
        for (final s in [1, 2, 3])
          tester.getTopLeft(find.byKey(Key('stop-$s'))).dy,
      ];
      expect(y[0] < y[1] && y[1] < y[2], isTrue);
      expect(find.text('Pooja Tiwari'), findsOneWidget);
      expect(find.textContaining('MUJ2427020010'), findsOneWidget);
      expect(find.text('First pickup'), findsOneWidget);
      expect(find.text('+0.51 km'), findsOneWidget);
      expect(find.text('3.67 average from 3 ratings'), findsOneWidget);
    });

    testWidgets('a screen reader hears one stop at a time, not one blob',
        (tester) async {
      useTallSurface(tester);
      final semantics = tester.ensureSemantics();
      final fake = FakeHttpClient();
      stubCommute(fake);

      await pumpScreen(tester, const DriverCommuteScreen(), fake: fake);

      final stop = tester.getSemantics(find.byKey(const Key('stop-2'))).label;
      expect(stop, contains('Riya Malhotra'));
      expect(stop, isNot(contains('Pooja Tiwari')));
      // The seat bar is decorative; it must not swallow the card's text.
      expect(
        find.bySemanticsLabel(RegExp('Cab 02.*Seats')),
        findsNothing,
      );
      expect(find.byType(LinearProgressIndicator), findsOneWidget);
      // Section titles are headings, so a screen reader can jump between them.
      expect(
        tester.getSemantics(find.text('Morning run')),
        matchesSemantics(label: 'Morning run', isHeader: true),
      );
      semantics.dispose();
    });

    testWidgets('reads only, from the three commute endpoints', (tester) async {
      final fake = FakeHttpClient();
      stubCommute(fake);

      await pumpScreen(tester, const DriverCommuteScreen(), fake: fake);

      expect(fake.calls.toSet(), {
        'GET /driver/dashboard/',
        'GET /driver/route/',
        'GET /driver/roster/',
      });
    });

    testWidgets('a driver with no cab is told so, with no route',
        (tester) async {
      final fake = FakeHttpClient();
      stubCommute(fake, withCab: false);

      await pumpScreen(tester, const DriverCommuteScreen(), fake: fake);

      expect(find.byKey(const Key('no-cab')), findsOneWidget);
      expect(find.text('No cab assigned yet'), findsOneWidget);
      expect(find.byKey(const Key('cab-card')), findsNothing);
      expect(find.text('Morning run'), findsNothing);
      // Ratings do not depend on a cab, so the way to them stays.
      expect(find.byKey(const Key('open-ratings-tile')), findsOneWidget);
    });

    testWidgets('a failed load shows an error, and Retry recovers',
        (tester) async {
      final fake = FakeHttpClient();
      stubCommute(fake);
      fake.on('GET', '/driver/route/', body: {'detail': 'boom'}, status: 500);

      await pumpScreen(tester, const DriverCommuteScreen(), fake: fake);
      expect(find.text('Retry'), findsOneWidget);
      expect(find.byKey(const Key('cab-card')), findsNothing);

      fake.on('GET', '/driver/route/', body: routeJson());
      await tester.tap(find.text('Retry'));
      await settle(tester);

      expect(find.text('Retry'), findsNothing);
      expect(find.byKey(const Key('cab-card')), findsOneWidget);
    });

    testWidgets('the ratings tile opens the ratings screen', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient();
      stubCommute(fake);
      fake.on('GET', '/driver/performance/', body: performanceJson());

      await pumpScreen(tester, const DriverCommuteScreen(), fake: fake);
      await tester.tap(find.byKey(const Key('open-ratings-tile')));
      await tester.pumpAndSettle();

      expect(find.byType(DriverRatingsScreen), findsOneWidget);
      expect(find.byKey(const Key('average-rating')), findsOneWidget);
    });
  });

  group('DriverRatingsScreen', () {
    testWidgets('shows the average, each aspect, the spread and comments',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient();
      fake.on('GET', '/driver/performance/', body: performanceJson());

      await pumpScreen(tester, const DriverRatingsScreen(), fake: fake);

      expect(find.text('4.33'), findsNWidgets(2)); // headline and Behaviour
      expect(find.text('from 3 ratings'), findsOneWidget);
      expect(find.text('87'), findsOneWidget);
      expect(find.text('Punctuality'), findsOneWidget);
      // An aspect nobody rated says so instead of showing a zero.
      expect(find.text('Not rated yet'), findsOneWidget);
      expect(
        tester.widget<Text>(find.byKey(const Key('score-4-count'))).data,
        '2',
      );
      expect(find.text('Good trip, slightly long route.'), findsOneWidget);
      expect(find.textContaining('anonymous'), findsOneWidget);
    });

    testWidgets('an unrated driver sees no zeros dressed up as scores',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient();
      fake.on('GET', '/driver/performance/',
          body: performanceJson(rated: false));

      await pumpScreen(tester, const DriverRatingsScreen(), fake: fake);

      expect(
        tester.widget<Text>(find.byKey(const Key('average-rating'))).data,
        '—',
      );
      // The headline, plus each of the four aspects.
      expect(find.text('Not rated yet'), findsNWidgets(5));
      expect(find.text('Scores given'), findsNothing);
      expect(find.text('No written feedback yet'), findsOneWidget);
    });

    testWidgets('a ratings failure does not leak onto the commute screen',
        (tester) async {
      final fake = FakeHttpClient();
      fake.on('GET', '/driver/performance/', body: {}, status: 500);

      final controllers =
          await pumpScreen(tester, const DriverRatingsScreen(), fake: fake);

      expect(find.text('Retry'), findsOneWidget);
      expect(controllers.performance.error, isNotNull);
      expect(controllers.commute.error, isNull);
    });
  });

  group('DriverHome', () {
    testWidgets('links to the commute screen', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()..stubDriver();
      stubCommute(fake);

      await pumpScreen(
        tester,
        const Scaffold(body: DriverHome()),
        fake: fake,
      );
      await tester.tap(find.byKey(const Key('open-commute-tile')));
      await tester.pumpAndSettle();

      expect(find.byType(DriverCommuteScreen), findsOneWidget);
      expect(find.text('Cab 02'), findsOneWidget);
    });
  });
}
