// Student booking screens, driven through the real ApiClient against a
// scripted HTTP layer. No screen fakes its own state.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/features/student/book_ride_screen.dart';
import 'package:stcl_mobile/features/student/ride_details_screen.dart';
import 'package:stcl_mobile/features/student/ride_history_screen.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

void main() {
  group('BookRideScreen', () {
    testWidgets('renders the booking form', (tester) async {
      final fake = FakeHttpClient();
      await pumpScreen(tester, const BookRideScreen(), fake: fake);

      expect(find.text('Book a ride'), findsOneWidget);
      expect(find.byKey(const Key('pickup-field')), findsOneWidget);
      expect(find.byKey(const Key('destination-field')), findsOneWidget);
      expect(find.byKey(const Key('ride-type-selector')), findsOneWidget);
      expect(find.byKey(const Key('confirm-booking-button')), findsOneWidget);
      // No fare until a destination is chosen.
      expect(find.byKey(const Key('fare-amount')), findsNothing);
    });

    testWidgets('requires a destination before booking', (tester) async {
      final fake = FakeHttpClient();
      await pumpScreen(tester, const BookRideScreen(), fake: fake);

      await tester.tap(find.byKey(const Key('confirm-booking-button')));
      await tester.pumpAndSettle();

      expect(find.text('Choose a destination.'), findsOneWidget);
      // Nothing was sent to the backend.
      expect(fake.wasCalled('POST', '/rides/'), isFalse);
    });

    testWidgets('shows the quoted fare once a destination is chosen', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..on('POST', '/rides/quote/', body: quoteJson);
      await pumpScreen(tester, const BookRideScreen(), fake: fake);

      await _chooseDestination(tester);

      expect(fake.wasCalled('POST', '/rides/quote/'), isTrue);
      expect(find.byKey(const Key('fare-amount')), findsOneWidget);
      expect(find.text('₹259.08'), findsOneWidget);
    });

    testWidgets('Book Now posts a NOW ride and confirms it', (tester) async {
      final fake = FakeHttpClient()
        ..on('POST', '/rides/quote/', body: quoteJson)
        ..on('POST', '/rides/', body: rideJson(), status: 201);

      await pumpScreen(tester, const BookRideScreen(), fake: fake);
      await _chooseDestination(tester);

      await tester.tap(find.byKey(const Key('confirm-booking-button')));
      await tester.pumpAndSettle();

      expect(fake.wasCalled('POST', '/rides/'), isTrue);
      final sent = fake.bodies.last;
      expect(sent['ride_type'], 'NOW');
      expect(sent['pickup_address'], isNotNull);
      expect(sent['dropoff_address'], 'Vaishali Nagar');
      expect(sent.containsKey('scheduled_for'), isFalse);

      // Confirmation screen.
      expect(find.text('Looking for a driver'), findsOneWidget);
      expect(find.byKey(const Key('track-ride-button')), findsOneWidget);
    });

    testWidgets('Schedule Ride requires a date and time', (tester) async {
      final fake = FakeHttpClient()
        ..on('POST', '/rides/quote/', body: quoteJson);
      await pumpScreen(tester, const BookRideScreen(), fake: fake);
      await _chooseDestination(tester);

      await tester.tap(find.text('Schedule'));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('date-picker')), findsOneWidget);
      expect(find.byKey(const Key('time-picker')), findsOneWidget);

      await tester.tap(find.byKey(const Key('confirm-booking-button')));
      await tester.pumpAndSettle();

      expect(
        find.text('Choose a date for your scheduled ride.'),
        findsOneWidget,
      );
      expect(fake.wasCalled('POST', '/rides/'), isFalse);
    });

    testWidgets('surfaces a backend validation error without a stack trace', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..on('POST', '/rides/quote/', body: quoteJson)
        ..on(
          'POST',
          '/rides/',
          body: {
            'scheduled_for': ['Pickup time must be in the future.']
          },
          status: 400,
        );

      await pumpScreen(tester, const BookRideScreen(), fake: fake);
      await _chooseDestination(tester);
      await tester.tap(find.byKey(const Key('confirm-booking-button')));
      await tester.pumpAndSettle();

      expect(find.text('Pickup time must be in the future.'), findsOneWidget);
      expect(find.textContaining('Exception'), findsNothing);
    });

    testWidgets('surfaces a network failure in plain language', (tester) async {
      // No handler registered for the quote, and /rides/ returns a 500.
      final fake = FakeHttpClient()
        ..on('POST', '/rides/quote/', body: quoteJson)
        ..on('POST', '/rides/', body: {'detail': ''}, status: 500);

      await pumpScreen(tester, const BookRideScreen(), fake: fake);
      await _chooseDestination(tester);
      await tester.tap(find.byKey(const Key('confirm-booking-button')));
      await tester.pumpAndSettle();

      expect(
        find.textContaining('STCL server had a problem'),
        findsOneWidget,
      );
    });
  });

  group('RideDetailsScreen', () {
    testWidgets('shows REQUESTED with no driver yet', (tester) async {
      final fake = FakeHttpClient()..stubStudent(activeRide: rideJson());

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: 'aaaaaaaa-0000-0000-0000-000000000001'),
        fake: fake,
      );

      expect(find.byKey(const Key('ride-state-hint')), findsOneWidget);
      expect(find.text('Looking for a nearby driver…'), findsOneWidget);
      expect(find.byKey(const Key('driver-card')), findsNothing);
      expect(find.textContaining('Waiting for a driver'), findsOneWidget);
    });

    testWidgets('shows ACCEPTED with driver and vehicle after a re-fetch', (
      tester,
    ) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'ACCEPTED',
            stateLabel: 'Accepted',
            driver: driverJson,
            vehicle: vehicleJson,
            allowedTransitions: const ['DRIVER_ARRIVING', 'CANCELLED'],
          ),
        );

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: 'aaaaaaaa-0000-0000-0000-000000000001'),
        fake: fake,
      );

      expect(find.text('Your driver is assigned.'), findsOneWidget);
      expect(find.byKey(const Key('driver-card')), findsOneWidget);
      expect(find.byKey(const Key('driver-name')), findsOneWidget);
      expect(find.text('David Kumar'), findsOneWidget);
      expect(find.byKey(const Key('vehicle-registration')), findsOneWidget);
      expect(find.text('RJ14-CA-2026'), findsOneWidget);
    });

    testWidgets('the driver appears only after the backend says so', (
      tester,
    ) async {
      // First read: still REQUESTED. Second read: ACCEPTED.
      final fake = FakeHttpClient()..stubStudent(activeRide: rideJson());

      final controllers = await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: 'aaaaaaaa-0000-0000-0000-000000000001'),
        fake: fake,
      );
      expect(find.byKey(const Key('driver-card')), findsNothing);

      // The backend state changes (a driver accepted elsewhere).
      fake.on(
        'GET',
        '/rides/active/',
        body: rideJson(
          state: 'ACCEPTED',
          stateLabel: 'Accepted',
          driver: driverJson,
          vehicle: vehicleJson,
        ),
      );

      await controllers.student.refreshActiveRide();
      await settle(tester);

      expect(find.byKey(const Key('driver-card')), findsOneWidget);
      expect(find.text('David Kumar'), findsOneWidget);
    });

    testWidgets('handles having no active ride', (tester) async {
      final fake = FakeHttpClient()..stubStudent();

      await pumpScreen(
        tester,
        const RideDetailsScreen(rideId: 'missing'),
        fake: fake,
      );

      expect(find.text('No active ride'), findsOneWidget);
    });
  });

  group('RideHistoryScreen', () {
    testWidgets('lists past rides with fare and status', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent(
          history: [
            rideJson(
              state: 'COMPLETED',
              stateLabel: 'Completed',
              fare: '150.00',
            ),
            rideJson(
              id: 'bbbbbbbb-0000-0000-0000-000000000002',
              state: 'CANCELLED',
              stateLabel: 'Cancelled',
              fare: '80.00',
            ),
          ],
        );

      final controllers =
          await pumpScreen(tester, const RideHistoryScreen(), fake: fake);
      await controllers.student.refresh();
      await tester.pumpAndSettle();

      expect(find.text('Completed'), findsOneWidget);
      expect(find.text('Cancelled'), findsOneWidget);
      expect(find.text('₹150'), findsOneWidget);
      expect(find.text('₹80'), findsOneWidget);
    });

    testWidgets('shows an empty state with no rides', (tester) async {
      final fake = FakeHttpClient()..stubStudent();
      final controllers =
          await pumpScreen(tester, const RideHistoryScreen(), fake: fake);
      await controllers.student.refresh();
      await tester.pumpAndSettle();

      expect(find.text('No rides yet'), findsOneWidget);
    });
  });
}

/// Pick a destination from the dropdown, which triggers a fare quote.
Future<void> _chooseDestination(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('destination-field')));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Vaishali Nagar').last);
  await tester.pumpAndSettle();
}
