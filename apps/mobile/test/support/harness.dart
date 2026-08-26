import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:stcl_mobile/features/auth/session.dart';
import 'package:stcl_mobile/features/rides/ride_controllers.dart';
import 'package:stcl_mobile/features/rides/rides_repository.dart';
import 'package:stcl_mobile/shared/theme.dart';

import 'fake_api.dart';

/// Pump a single screen with the ride controllers wired to [fake].
///
/// Returns the controllers so a test can assert on state as well as pixels.
Future<({StudentRidesController student, DriverRidesController driver})>
    pumpScreen(
  WidgetTester tester,
  Widget screen, {
  required FakeHttpClient fake,
}) async {
  final client = fakeApiClient(fake);
  final repository = RidesRepository(client);
  final studentController = StudentRidesController(repository);
  final driverController = DriverRidesController(repository);

  await tester.pumpWidget(
    MultiProvider(
      providers: [
        // The dashboards read Session only for the greeting; a bare instance is
        // enough to render them in isolation.
        ChangeNotifierProvider(create: (_) => Session(client: client)),
        ChangeNotifierProvider.value(value: studentController),
        ChangeNotifierProvider.value(value: driverController),
      ],
      child: MaterialApp(
        theme: buildTheme(Brightness.light),
        home: screen,
      ),
    ),
  );
  await settle(tester);
  return (student: studentController, driver: driverController);
}

/// Advance frames enough for in-flight futures to complete.
///
/// `pumpAndSettle` cannot be used on screens that show an indefinite
/// `CircularProgressIndicator` (the "waiting for a driver" card) — that
/// animation never ends, so settling times out. Bounded pumps let the async
/// work finish without waiting for animations to stop.
Future<void> settle(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 100));
  await tester.pump(const Duration(milliseconds: 100));
}
