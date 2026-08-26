// Smoke test: the app builds and the role gate shows sign-in when signed out.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/app.dart';
import 'package:stcl_mobile/core/api/api_client.dart';

void main() {
  testWidgets('unauthenticated app shows the sign-in screen', (tester) async {
    await tester.pumpWidget(StclApp(client: ApiClient()));

    expect(find.text('STCL'), findsOneWidget);
    expect(find.text('Student Commute and Logistics'), findsOneWidget);
    expect(find.widgetWithText(TextFormField, 'Phone number'), findsOneWidget);
    expect(find.widgetWithText(TextFormField, 'Password'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
  });

  testWidgets('empty form shows validation errors and does not sign in', (
    tester,
  ) async {
    await tester.pumpWidget(StclApp(client: ApiClient()));

    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pump();

    expect(find.text('Enter your phone number'), findsOneWidget);
    expect(find.text('Enter your password'), findsOneWidget);

    // Still on sign-in — no role shell was routed to.
    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
  });
}
