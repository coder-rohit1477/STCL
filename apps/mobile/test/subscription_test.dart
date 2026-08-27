import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/core/domain/generated.dart';
import 'package:stcl_mobile/features/payments/models/subscription.dart';
import 'package:stcl_mobile/features/payments/subscription_screen.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

const _planId = 'dddddddd-0000-0000-0000-000000000001';
const _paymentId = 'cccccccc-0000-0000-0000-000000000001';

/// A fake wired for the whole plan flow: quote, create, pay, re-read.
///
/// The re-read is what proves activation: the screen never marks a plan active
/// itself, it asks the server what the plan is now.
FakeHttpClient planFlow() {
  final active = subscriptionJson(
    state: 'ACTIVE',
    activatedAt: '2026-08-27T12:01:00Z',
  );
  return FakeHttpClient()
    ..on('GET', '/subscriptions/', body: [subscriptionJson()])
    ..on('GET', '/subscriptions/active/',
        body: {'detail': 'No active plan.'}, status: 404)
    ..on('POST', '/subscriptions/quote/', body: planQuoteJson)
    ..on('POST', '/subscriptions/', body: {
      'subscription': subscriptionJson(),
      'order': orderJson(
        payment: paymentJson(
          amount: '7772.40',
          settles: 'SUBSCRIPTION',
          rideId: null,
          subscriptionId: _planId,
        ),
        amountMinor: 777240,
      ),
    })
    ..on('POST', '/payments/$_paymentId/demo-complete/',
        body: paymentJson(
          amount: '7772.40',
          state: 'PAID',
          settles: 'SUBSCRIPTION',
          rideId: null,
          subscriptionId: _planId,
          paidAt: '2026-08-27T12:01:00Z',
          verifiedAt: '2026-08-27T12:01:00Z',
        ))
    // After payment the plan reads back ACTIVE from the backend.
    ..on('GET', '/subscriptions/', body: [active])
    ..on('GET', '/subscriptions/active/', body: active);
}

void main() {
  group('Subscription model', () {
    test('decodes an active plan', () {
      final plan = Subscription.fromJson(
        subscriptionJson(
          state: 'ACTIVE',
          weekdays: const ['TUE', 'THU'],
          pickupTime: '07:45:00',
          ridesUsed: 1,
          activatedAt: '2026-08-27T12:01:00Z',
        ),
      );

      expect(plan.id, _planId);
      expect(plan.state, SubscriptionState.active);
      expect(plan.isActive, isTrue);
      expect(plan.weekdays, ['TUE', 'THU']);
      expect(plan.ridesRemaining, 39);
      expect(plan.activatedAt, isNotNull);
    });

    test('a pending plan is not active', () {
      final plan = Subscription.fromJson(subscriptionJson());

      expect(plan.state, SubscriptionState.pending);
      expect(plan.isActive, isFalse);
      expect(plan.activatedAt, isNull);
    });

    test('a quote states the fixed pricing model and the saving', () {
      final quote = SubscriptionQuote.fromJson(planQuoteJson);

      expect(quote.monthlyAmount, '7772.40');
      expect(quote.undiscounted, '10363.20');
      expect(quote.discountPercent, 25);
      expect(quote.pricingModel, 'FIXED');
    });
  });

  group('SubscriptionScreen', () {
    testWidgets('offers to set up a plan when there is none', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/subscriptions/', body: <Map<String, dynamic>>[])
        ..on('GET', '/subscriptions/active/',
            body: {'detail': 'No active plan.'}, status: 404);

      await pumpScreen(tester, const SubscriptionScreen(), fake: fake);

      expect(find.byKey(const Key('no-plan-card')), findsOneWidget);
      expect(find.text('No monthly plan yet'), findsOneWidget);
    });

    testWidgets('shows the active plan the backend returned', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/subscriptions/', body: [
          subscriptionJson(
              state: 'ACTIVE', activatedAt: '2026-08-27T12:00:00Z'),
        ])
        ..on('GET', '/subscriptions/active/',
            body: subscriptionJson(
              state: 'ACTIVE',
              activatedAt: '2026-08-27T12:00:00Z',
            ));

      await pumpScreen(tester, const SubscriptionScreen(), fake: fake);

      expect(find.text('Active plan'), findsOneWidget);
      expect(find.byType(SubscriptionCard), findsOneWidget);
      expect(find.text('₹9583.20'), findsOneWidget);
      expect(find.text('40 of 40 left'), findsOneWidget);
      expect(find.text('Active'), findsOneWidget);
    });

    testWidgets('says billing is not automatic in this prototype',
        (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/subscriptions/', body: <Map<String, dynamic>>[])
        ..on('GET', '/subscriptions/active/',
            body: {'detail': 'No active plan.'}, status: 404);

      await pumpScreen(tester, const SubscriptionScreen(), fake: fake);

      await tester.scrollUntilVisible(
        find.textContaining('Billing is not automatic'),
        200,
      );
      expect(find.textContaining('Billing is not automatic'), findsOneWidget);
    });

    testWidgets('cancelling asks first, then calls the backend',
        (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/subscriptions/', body: [
          subscriptionJson(
              state: 'ACTIVE', activatedAt: '2026-08-27T12:00:00Z'),
        ])
        ..on('GET', '/subscriptions/active/',
            body: subscriptionJson(
              state: 'ACTIVE',
              activatedAt: '2026-08-27T12:00:00Z',
            ))
        ..on('DELETE', '/subscriptions/$_planId/',
            body: subscriptionJson(
              state: 'CANCELLED',
              cancelledAt: '2026-08-27T13:00:00Z',
            ));

      await pumpScreen(tester, const SubscriptionScreen(), fake: fake);

      await tester.tap(find.byKey(const Key('cancel-plan-button')));
      await settle(tester);
      expect(fake.wasCalled('DELETE', '/subscriptions/$_planId/'), isFalse);

      await tester.tap(find.byKey(const Key('confirm-cancel-plan')));
      await settle(tester);
      expect(fake.wasCalled('DELETE', '/subscriptions/$_planId/'), isTrue);
    });
  });

  group('CreateSubscriptionScreen', () {
    testWidgets('prices the route from the backend', (tester) async {
      final fake = planFlow();

      final controllers = await pumpScreen(
        tester,
        const CreateSubscriptionScreen(),
        fake: fake,
      );
      await controllers.subscriptions.priceRoute(
        pickupAddress: 'MUJ — Main Gate',
        pickupLatitude: '26.843100',
        pickupLongitude: '75.565100',
        dropoffAddress: 'Vaishali Nagar',
        dropoffLatitude: '26.909700',
        dropoffLongitude: '75.742500',
      );
      await settle(tester);

      expect(fake.wasCalled('POST', '/subscriptions/quote/'), isTrue);
      expect(find.byKey(const Key('plan-monthly-amount')), findsOneWidget);
      expect(find.text('₹7772.40'), findsWidgets);
      // The quote request carries a route, never a price.
      final quoted = fake.bodies.last;
      expect(quoted.containsKey('monthly_amount'), isFalse);
      expect(quoted.containsKey('amount'), isFalse);
      expect(quoted['pickup_latitude'], '26.843100');
    });

    testWidgets('weekdays default to the working week', (tester) async {
      await pumpScreen(tester, const CreateSubscriptionScreen(),
          fake: planFlow());

      for (final day in ['MON', 'TUE', 'WED', 'THU', 'FRI']) {
        final chip = tester.widget<FilterChip>(find.byKey(Key('day-$day')));
        expect(chip.selected, isTrue, reason: '$day should start selected');
      }
      for (final day in ['SAT', 'SUN']) {
        final chip = tester.widget<FilterChip>(find.byKey(Key('day-$day')));
        expect(chip.selected, isFalse, reason: '$day should start unselected');
      }
    });

    testWidgets('every weekday chip comes from the shared contract',
        (tester) async {
      await pumpScreen(tester, const CreateSubscriptionScreen(),
          fake: planFlow());

      for (final day in Weekday.values) {
        expect(
          find.byKey(Key('day-${day.wire}')),
          findsOneWidget,
          reason: '${day.wire} is in the contract and must be offered',
        );
      }
    });

    testWidgets('refuses to start a plan with no destination', (tester) async {
      final fake = planFlow();

      await pumpScreen(tester, const CreateSubscriptionScreen(), fake: fake);

      await tester.tap(find.byKey(const Key('confirm-plan-button')));
      await settle(tester);

      expect(find.byKey(const Key('plan-problem')), findsOneWidget);
      expect(find.text('Choose a destination.'), findsOneWidget);
      expect(fake.wasCalled('POST', '/subscriptions/'), isFalse);
    });

    testWidgets('a plan becomes active only after the server verifies payment',
        (tester) async {
      final fake = planFlow();

      final controllers = await pumpScreen(
        tester,
        const CreateSubscriptionScreen(),
        fake: fake,
      );

      final checkout = await controllers.subscriptions.startPlan(
        pickupAddress: 'MUJ — Main Gate',
        pickupLatitude: '26.843100',
        pickupLongitude: '75.565100',
        dropoffAddress: 'Vaishali Nagar',
        dropoffLatitude: '26.909700',
        dropoffLongitude: '75.742500',
        weekdays: const ['MON', 'WED'],
        pickupTime: '08:30',
      );

      // Created PENDING: the client has not made it active.
      expect(checkout!.subscription.state, SubscriptionState.pending);
      expect(controllers.subscriptions.active, isNull);

      final activated = await controllers.subscriptions.payForCheckout();

      expect(fake.wasCalled('POST', '/payments/$_paymentId/demo-complete/'),
          isTrue);
      expect(activated!.state, SubscriptionState.active);
      expect(controllers.subscriptions.active?.isActive, isTrue);
      // The plan was re-read from the backend, not patched locally.
      expect(fake.wasCalled('GET', '/subscriptions/active/'), isTrue);
    });

    testWidgets('the create request carries a route and schedule, no price',
        (tester) async {
      final fake = planFlow();

      final controllers = await pumpScreen(
        tester,
        const CreateSubscriptionScreen(),
        fake: fake,
      );
      await controllers.subscriptions.startPlan(
        pickupAddress: 'MUJ — Main Gate',
        pickupLatitude: '26.843100',
        pickupLongitude: '75.565100',
        dropoffAddress: 'Vaishali Nagar',
        dropoffLatitude: '26.909700',
        dropoffLongitude: '75.742500',
        weekdays: const ['TUE', 'THU'],
        pickupTime: '07:45',
      );

      final sent = fake.bodies.last;
      expect(sent['weekdays'], ['TUE', 'THU']);
      expect(sent['pickup_time'], '07:45');
      expect(sent.containsKey('amount'), isFalse);
      expect(sent.containsKey('state'), isFalse);
    });

    testWidgets('a rejected payment leaves the plan inactive', (tester) async {
      final fake = planFlow()
        ..on(
          'POST',
          '/payments/$_paymentId/demo-complete/',
          body: {
            'signature': ['Signature does not match.']
          },
          status: 400,
        )
        ..on('GET', '/subscriptions/active/',
            body: {'detail': 'No active plan.'}, status: 404);

      final controllers = await pumpScreen(
        tester,
        const CreateSubscriptionScreen(),
        fake: fake,
      );
      await controllers.subscriptions.startPlan(
        pickupAddress: 'MUJ — Main Gate',
        pickupLatitude: '26.843100',
        pickupLongitude: '75.565100',
        dropoffAddress: 'Vaishali Nagar',
        dropoffLatitude: '26.909700',
        dropoffLongitude: '75.742500',
        weekdays: const ['MON'],
        pickupTime: '08:30',
      );

      final activated = await controllers.subscriptions.payForCheckout();

      expect(activated, isNull);
      expect(controllers.subscriptions.active, isNull);
      expect(controllers.subscriptions.error, isNotNull);
    });
  });
}
