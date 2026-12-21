import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:stcl_mobile/features/auth/session.dart';
import 'package:stcl_mobile/features/complaints/complaints_controller.dart';
import 'package:stcl_mobile/features/complaints/complaints_repository.dart';
import 'package:stcl_mobile/features/driver/commute/commute_controller.dart';
import 'package:stcl_mobile/features/driver/commute/commute_repository.dart';
import 'package:stcl_mobile/features/guardian/guardian_controller.dart';
import 'package:stcl_mobile/features/guardian/guardian_repository.dart';
import 'package:stcl_mobile/features/notifications/notifications_controller.dart';
import 'package:stcl_mobile/features/notifications/notifications_repository.dart';
import 'package:stcl_mobile/features/payments/payments_controller.dart';
import 'package:stcl_mobile/features/payments/payments_repository.dart';
import 'package:stcl_mobile/features/ratings/ratings_controller.dart';
import 'package:stcl_mobile/features/ratings/ratings_repository.dart';
import 'package:stcl_mobile/features/rides/live_track.dart';
import 'package:stcl_mobile/features/rides/ride_controllers.dart';
import 'package:stcl_mobile/features/rides/rides_repository.dart';
import 'package:stcl_mobile/features/safety/safety_repository.dart';
import 'package:stcl_mobile/features/safety/sos_controller.dart';
import 'package:stcl_mobile/features/verification/verification_controller.dart';
import 'package:stcl_mobile/features/verification/verification_repository.dart';
import 'package:stcl_mobile/shared/theme.dart';

import 'fake_api.dart';

/// The controllers a pumped screen was given, so tests can assert on state as
/// well as on pixels.
typedef Controllers = ({
  StudentRidesController student,
  DriverRidesController driver,
  RideTrackingController tracking,
  SosController sos,
  NotificationsController notifications,
  GuardianController guardian,
  PaymentsController payments,
  SubscriptionsController subscriptions,
  VerificationController verification,
  ComplaintsController complaints,
  DriverCommuteController commute,
  DriverPerformanceController performance,
  RatingsController ratings,
});

/// Pump a single screen with the ride controllers wired to [fake].
Future<Controllers> pumpScreen(
  WidgetTester tester,
  Widget screen, {
  required FakeHttpClient fake,
  Duration pollInterval = const Duration(seconds: 4),
  LiveTrackSource? live,
}) async {
  final client = fakeApiClient(fake);
  final repository = RidesRepository(client);
  final studentController = StudentRidesController(repository);
  final driverController = DriverRidesController(repository);
  final trackingController = RideTrackingController(
    repository,
    interval: pollInterval,
    live: live,
  );
  final sosController = SosController(SafetyRepository(client));
  final notificationsController = NotificationsController(
    NotificationsRepository(client),
  );
  final guardianController = GuardianController(GuardianRepository(client));
  final paymentsRepository = PaymentsRepository(client);
  final paymentsController = PaymentsController(paymentsRepository);
  final subscriptionsController = SubscriptionsController(paymentsRepository);
  final verificationController = VerificationController(
    VerificationRepository(client),
  );
  final complaintsController = ComplaintsController(
    ComplaintsRepository(client),
  );
  final commuteRepository = CommuteRepository(client);
  final commuteController = DriverCommuteController(commuteRepository);
  final performanceController = DriverPerformanceController(commuteRepository);
  final ratingsController = RatingsController(RatingsRepository(client));

  // The tracking controller owns a periodic timer, and the test framework fails
  // a test that leaves one pending. Disposing it here cancels the timer no
  // matter which path the test took.
  addTearDown(trackingController.dispose);

  await tester.pumpWidget(
    MultiProvider(
      providers: [
        // The dashboards read Session only for the greeting; a bare instance is
        // enough to render them in isolation.
        ChangeNotifierProvider(create: (_) => Session(client: client)),
        Provider<LiveTrackSource?>.value(value: live),
        ChangeNotifierProvider.value(value: studentController),
        ChangeNotifierProvider.value(value: driverController),
        ChangeNotifierProvider.value(value: trackingController),
        ChangeNotifierProvider.value(value: sosController),
        ChangeNotifierProvider.value(value: notificationsController),
        ChangeNotifierProvider.value(value: guardianController),
        ChangeNotifierProvider.value(value: paymentsController),
        ChangeNotifierProvider.value(value: subscriptionsController),
        ChangeNotifierProvider.value(value: verificationController),
        ChangeNotifierProvider.value(value: complaintsController),
        ChangeNotifierProvider.value(value: commuteController),
        ChangeNotifierProvider.value(value: performanceController),
        ChangeNotifierProvider.value(value: ratingsController),
      ],
      child: MaterialApp(
        theme: buildTheme(Brightness.light),
        home: screen,
      ),
    ),
  );
  await settle(tester);
  return (
    student: studentController,
    driver: driverController,
    tracking: trackingController,
    sos: sosController,
    notifications: notificationsController,
    guardian: guardianController,
    payments: paymentsController,
    subscriptions: subscriptionsController,
    verification: verificationController,
    complaints: complaintsController,
    commute: commuteController,
    performance: performanceController,
    ratings: ratingsController,
  );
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

/// Give the test surface enough height for a long scrolling form.
///
/// The default 800x600 surface is shorter than the documents screen, and a
/// `ListView` only builds what is on screen — so a field or button below the
/// fold is not in the tree at all and cannot be tapped. Taller is simpler and
/// more readable than scrolling to each control in turn.
void useTallSurface(WidgetTester tester, {double height = 2400}) {
  tester.view.physicalSize = Size(1000, height);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}
