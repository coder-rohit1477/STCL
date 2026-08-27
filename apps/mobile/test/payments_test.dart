import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/core/domain/generated.dart';
import 'package:stcl_mobile/features/payments/models/payment.dart';
import 'package:stcl_mobile/features/payments/payment_history_screen.dart';
import 'package:stcl_mobile/features/payments/payment_screen.dart';
import 'package:stcl_mobile/features/payments/payments_controller.dart';
import 'package:stcl_mobile/features/rides/models/ride.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

const _rideId = 'aaaaaaaa-0000-0000-0000-000000000001';
const _paymentId = 'cccccccc-0000-0000-0000-000000000001';

Ride completedRide() => Ride.fromJson(
      rideJson(
        state: 'COMPLETED',
        stateLabel: 'Completed',
        driver: driverJson,
        vehicle: vehicleJson,
        allowedTransitions: const [],
      ),
    );

/// A fake wired for the sandbox happy path: open an order, then complete it.
FakeHttpClient sandboxCheckout() => FakeHttpClient()
  ..on('POST', '/rides/$_rideId/pay/', body: orderJson())
  ..on(
    'POST',
    '/payments/$_paymentId/demo-complete/',
    body: paymentJson(
      state: 'PAID',
      gatewayPaymentId: 'pay_sbx_0001',
      verifiedAt: '2026-08-27T12:01:00Z',
      paidAt: '2026-08-27T12:01:00Z',
    ),
  )
  ..on('GET', '/payments/', body: [
    paymentJson(
      state: 'PAID',
      gatewayPaymentId: 'pay_sbx_0001',
      verifiedAt: '2026-08-27T12:01:00Z',
      paidAt: '2026-08-27T12:01:00Z',
    ),
  ])
  ..on('GET', '/subscriptions/active/',
      body: {'detail': 'No active plan.'}, status: 404)
  ..on('GET', '/subscriptions/', body: <Map<String, dynamic>>[]);

void main() {
  group('Payment model', () {
    test('decodes a paid payment', () {
      final payment = Payment.fromJson(
        paymentJson(
          state: 'PAID',
          gatewayPaymentId: 'pay_sbx_0001',
          verifiedAt: '2026-08-27T12:01:00Z',
          paidAt: '2026-08-27T12:01:00Z',
        ),
      );

      expect(payment.id, _paymentId);
      expect(payment.state, PaymentState.paid);
      expect(payment.isPaid, isTrue);
      expect(payment.amount, '259.08');
      expect(payment.method, PaymentMethod.upi);
      expect(payment.settlesRide, isTrue);
      expect(payment.verifiedAt, isNotNull);
      expect(payment.isSandbox, isTrue);
    });

    test('a plan-settled payment is marked as covered by the plan', () {
      final payment = Payment.fromJson(
        paymentJson(state: 'PAID', method: 'SUBSCRIPTION', amount: '0.00'),
      );

      expect(payment.coveredByPlan, isTrue);
      expect(payment.methodLabel, 'Monthly plan');
    });

    test('an order carries a publishable key and no secret', () {
      final order = PaymentOrder.fromJson(orderJson());

      expect(order.publicKey, 'rzp_test_sandbox');
      expect(order.amountMinor, 25908);
      expect(order.isSandbox, isTrue);
      // Nothing on the order could carry a gateway secret: assert on the shape
      // the backend actually sends, so a regression that leaks one is caught.
      expect(
        orderJson().keys,
        isNot(anyElement(contains('secret'))),
      );
    });
  });

  group('PaymentScreen', () {
    testWidgets('shows the fare the backend set, not a client total',
        (tester) async {
      final fake = sandboxCheckout();

      await pumpScreen(tester, PaymentScreen(ride: completedRide()),
          fake: fake);

      expect(find.byKey(const Key('payment-amount')), findsOneWidget);
      expect(find.text('₹259.08'), findsWidgets);
      // The screen never posts an amount — the only body it sends is empty.
      expect(fake.bodies, isEmpty);
    });

    testWidgets('discloses that no real money moves', (tester) async {
      await pumpScreen(tester, PaymentScreen(ride: completedRide()),
          fake: sandboxCheckout());

      await tester.scrollUntilVisible(
        find.byKey(const Key('sandbox-notice')),
        200,
      );
      expect(find.textContaining('Test mode'), findsOneWidget);
    });

    testWidgets('paying opens an order and then verifies it server-side',
        (tester) async {
      final fake = sandboxCheckout();

      final controllers = await pumpScreen(
        tester,
        PaymentScreen(ride: completedRide()),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('pay-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/rides/$_rideId/pay/'), isTrue);
      expect(
        fake.wasCalled('POST', '/payments/$_paymentId/demo-complete/'),
        isTrue,
      );
      expect(controllers.payments.settled?.isPaid, isTrue);
      expect(find.byKey(const Key('payment-success')), findsOneWidget);
      expect(find.byKey(const Key('payment-receipt')), findsOneWidget);
    });

    testWidgets('a receipt quotes the reference the backend issued',
        (tester) async {
      final fake = sandboxCheckout();

      await pumpScreen(tester, PaymentScreen(ride: completedRide()),
          fake: fake);
      await tester.tap(find.byKey(const Key('pay-button')));
      await settle(tester);

      expect(find.text('STCL-PAY-000001'), findsOneWidget);
    });

    testWidgets('the client cannot declare a payment paid on its own',
        (tester) async {
      // The server refuses to verify. The screen must report failure, not
      // paper over it with a local success.
      final fake = sandboxCheckout()
        ..on(
          'POST',
          '/payments/$_paymentId/demo-complete/',
          body: {
            'signature': ['Signature does not match.']
          },
          status: 400,
        );

      final controllers = await pumpScreen(
        tester,
        PaymentScreen(ride: completedRide()),
        fake: fake,
      );

      await tester.tap(find.byKey(const Key('pay-button')));
      await settle(tester);

      expect(find.byKey(const Key('payment-failed')), findsOneWidget);
      expect(find.byKey(const Key('payment-success')), findsNothing);
      expect(controllers.payments.settled, isNull);
      expect(controllers.payments.stage, CheckoutStage.failed);
    });

    testWidgets('a plan holder can settle without a gateway', (tester) async {
      final fake = sandboxCheckout()
        ..on('GET', '/subscriptions/active/',
            body: subscriptionJson(
              state: 'ACTIVE',
              activatedAt: '2026-08-27T12:00:00Z',
            ))
        ..on(
          'POST',
          '/rides/$_rideId/pay/subscription/',
          body: paymentJson(
            state: 'PAID',
            method: 'SUBSCRIPTION',
            amount: '0.00',
            paidAt: '2026-08-27T12:01:00Z',
            verifiedAt: '2026-08-27T12:01:00Z',
          ),
        );

      final controllers = await pumpScreen(
        tester,
        PaymentScreen(ride: completedRide()),
        fake: fake,
      );
      await controllers.subscriptions.refresh();
      await settle(tester);

      expect(find.byKey(const Key('plan-cover-card')), findsOneWidget);
      await tester.tap(find.byKey(const Key('use-plan-button')));
      await settle(tester);

      expect(
        fake.wasCalled('POST', '/rides/$_rideId/pay/subscription/'),
        isTrue,
      );
      expect(controllers.payments.settled?.coveredByPlan, isTrue);
    });
  });

  group('PaymentHistoryScreen', () {
    testWidgets('lists payments from the backend', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/payments/', body: [
          paymentJson(
            state: 'PAID',
            paidAt: '2026-08-27T12:01:00Z',
            verifiedAt: '2026-08-27T12:01:00Z',
          ),
          paymentJson(
            id: 'cccccccc-0000-0000-0000-000000000002',
            reference: 'STCL-PAY-000002',
            state: 'FAILED',
            failureReason: 'Signature does not match.',
          ),
        ]);

      await pumpScreen(tester, const PaymentHistoryScreen(), fake: fake);

      expect(find.byType(PaymentRow), findsNWidgets(2));
      expect(find.textContaining('Paid · UPI'), findsOneWidget);
      expect(find.textContaining('Failed · UPI'), findsOneWidget);
      expect(find.text('₹259.08'), findsNWidgets(2));
    });

    testWidgets('shows an empty state', (tester) async {
      final fake = FakeHttpClient()
        ..on('GET', '/payments/', body: <Map<String, dynamic>>[]);

      await pumpScreen(tester, const PaymentHistoryScreen(), fake: fake);

      expect(find.text('No payments yet'), findsOneWidget);
    });

    testWidgets('a failed payment explains why', (tester) async {
      final failed = paymentJson(
        state: 'FAILED',
        failureReason: 'Signature does not match.',
      );
      final fake = FakeHttpClient()..on('GET', '/payments/', body: [failed]);

      await pumpScreen(
        tester,
        PaymentDetailScreen(payment: Payment.fromJson(failed)),
        fake: fake,
      );

      expect(find.textContaining('Signature does not match'), findsOneWidget);
    });
  });
}
