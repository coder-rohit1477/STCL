// The driver's side of document verification.
//
// The rule these tests guard: a driver submits, an **administrator** decides,
// and the app finds out by asking the backend again. Nothing here marks a
// driver verified locally, and no screen offers a control that would.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/features/driver/driver_home.dart';
import 'package:stcl_mobile/features/verification/driver_documents_screen.dart';
import 'package:stcl_mobile/features/verification/models/driver_profile.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

/// DriverHome is a scaffold *body* — its Switch needs a Material ancestor, the
/// same wrapper `driver_flow_test.dart` uses.
class _DriverScaffold extends StatelessWidget {
  const _DriverScaffold();

  @override
  Widget build(BuildContext context) => const Scaffold(body: DriverHome());
}

void main() {
  group('DriverHome verification card', () {
    testWidgets('an unverified driver is told an administrator must approve them',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver(online: false, verified: false)
        ..stubDriverProfile(hasSubmittedDocuments: true);

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);

      expect(find.byKey(const Key('verification-card')), findsOneWidget);
      expect(
        find.textContaining('with an administrator'),
        findsOneWidget,
      );
    });

    testWidgets('a driver who has submitted nothing is asked to submit',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver(online: false, verified: false)
        ..stubDriverProfile(hasSubmittedDocuments: false);

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);

      expect(find.text('Submit documents'), findsOneWidget);
    });

    testWidgets('a rejected driver sees the reason and can resubmit',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver(online: false, verified: false)
        ..stubDriverProfile(
          verificationState: 'REJECTED',
          hasSubmittedDocuments: true,
          rejectionReason: 'The licence photograph is unreadable.',
        );

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);

      expect(
        find.textContaining('The licence photograph is unreadable.'),
        findsOneWidget,
      );
      expect(find.text('Submit documents'), findsOneWidget);
    });

    testWidgets('a verified driver sees no verification card', (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..stubDriver(online: true, verified: true)
        ..stubDriverProfile(verificationState: 'VERIFIED', isOnline: true);

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);

      expect(find.byKey(const Key('verification-card')), findsNothing);
      // The documents are still reachable, just not shouted about.
      expect(find.byKey(const Key('open-documents-tile')), findsOneWidget);
    });

    testWidgets('the dashboard reads the verification profile from the backend',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver(online: false, verified: false)
        ..stubDriverProfile(hasSubmittedDocuments: true);

      await pumpScreen(tester, const _DriverScaffold(), fake: fake);

      expect(fake.wasCalled('GET', '/driver/profile/'), isTrue);
    });
  });

  group('DriverDocumentsScreen', () {
    testWidgets('lists the three documents an administrator reviews',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriverProfile(hasSubmittedDocuments: true);

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      expect(find.text('Driving licence'), findsOneWidget);
      expect(find.text('Government ID'), findsOneWidget);
      expect(find.text('Vehicle registration (RC)'), findsOneWidget);
    });

    testWidgets('says a document number was given but no scan attached',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriverProfile(hasSubmittedDocuments: true);

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      // Honest, not flattering: the backend reports has_file=false and the
      // screen repeats it rather than implying a document is on file.
      expect(find.text('Number given, no scan'), findsWidgets);
    });

    testWidgets('submitting posts the details and re-reads the state',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriverProfile(hasSubmittedDocuments: false)
        ..on('POST', '/driver/documents/',
            body: driverProfileJson(hasSubmittedDocuments: true));

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      await tester.enterText(
        find.byKey(const Key('licence-number-field')),
        'RJ14-2026-0606',
      );
      await tester.enterText(
        find.byKey(const Key('identity-number-field')),
        'AADHAAR-9999',
      );
      await tester.tap(find.byKey(const Key('submit-documents-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/driver/documents/'), isTrue);
      final body = fake.bodies.last;
      expect(body['licence_number'], 'RJ14-2026-0606');
      expect(body['identity_number'], 'AADHAAR-9999');
    });

    testWidgets('the submission carries no verification state', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriverProfile(hasSubmittedDocuments: false)
        ..on('POST', '/driver/documents/',
            body: driverProfileJson(hasSubmittedDocuments: true));

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      await tester.enterText(
        find.byKey(const Key('licence-number-field')),
        'RJ14-2026-0606',
      );
      await tester.enterText(
        find.byKey(const Key('identity-number-field')),
        'AADHAAR-9999',
      );
      await tester.tap(find.byKey(const Key('submit-documents-button')));
      await settle(tester);

      // A driver cannot verify themselves, and the client does not even try.
      expect(fake.bodies.last.containsKey('verification_state'), isFalse);
      expect(fake.bodies.last.containsKey('is_online'), isFalse);
    });

    testWidgets('refuses to submit an empty licence number', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriverProfile(hasSubmittedDocuments: false)
        ..on('POST', '/driver/documents/', body: driverProfileJson());

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      await tester.enterText(
        find.byKey(const Key('licence-number-field')),
        '',
      );
      await tester.tap(find.byKey(const Key('submit-documents-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/driver/documents/'), isFalse);
      expect(find.text('Enter your licence number'), findsOneWidget);
    });

    testWidgets('a verified driver is not offered a resubmission form',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriverProfile(
          verificationState: 'VERIFIED',
          hasSubmittedDocuments: true,
        );

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      expect(find.byKey(const Key('submit-documents-button')), findsNothing);
      expect(find.textContaining('Contact an administrator'), findsOneWidget);
    });

    testWidgets('registering a vehicle posts it without a verification state',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriverProfile(hasSubmittedDocuments: true)
        ..on('POST', '/driver/vehicle/',
            body: registeredVehicleJson(registrationNumber: 'RJ14-CB-0606'));

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      await tester.enterText(
        find.byKey(const Key('vehicle-registration-field')),
        'RJ14-CB-0606',
      );
      await tester.enterText(find.widgetWithText(TextFormField, 'Make'), 'Tata');
      await tester.enterText(
          find.widgetWithText(TextFormField, 'Model'), 'Tigor');
      await tester.tap(find.byKey(const Key('save-vehicle-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/driver/vehicle/'), isTrue);
      final body = fake.bodies.last;
      expect(body['registration_number'], 'RJ14-CB-0606');
      expect(body.containsKey('verification_state'), isFalse);
    });

    testWidgets('an existing vehicle shows its RC state', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriverProfile(
          hasSubmittedDocuments: true,
          vehicle: registeredVehicleJson(verificationState: 'PENDING'),
        );

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      expect(find.text('RJ14-CA-2026'), findsWidgets);
      expect(find.text('Pending review'), findsWidgets);
    });

    testWidgets('says plainly that attaching a scan is not in this phase',
        (tester) async {
      final fake = FakeHttpClient()..stubDriverProfile();

      useTallSurface(tester);
      await pumpScreen(tester, const DriverDocumentsScreen(), fake: fake);

      expect(find.textContaining('device file picker'), findsOneWidget);
    });
  });

  group('DriverProfile model', () {
    DriverProfile parse(Map<String, dynamic> json) =>
        DriverProfile.fromJson(json);

    test('a submitted PENDING driver is awaiting review', () {
      final profile = parse(driverProfileJson(hasSubmittedDocuments: true));

      expect(profile.isAwaitingReview, isTrue);
      expect(profile.needsSubmission, isFalse);
      expect(profile.canAcceptRides, isFalse);
    });

    test('a driver who submitted nothing is waiting on themselves', () {
      final profile = parse(driverProfileJson(hasSubmittedDocuments: false));

      expect(profile.isAwaitingReview, isFalse);
      expect(profile.needsSubmission, isTrue);
      expect(
        profile.statusSummary,
        contains('Submit your documents'),
      );
    });

    test('a rejected driver needs to resubmit and sees the reason', () {
      final profile = parse(driverProfileJson(
        verificationState: 'REJECTED',
        hasSubmittedDocuments: true,
        rejectionReason: 'Licence expired.',
      ));

      expect(profile.needsSubmission, isTrue);
      expect(profile.statusSummary, contains('Licence expired.'));
    });

    test('a verified offline driver is told to go online', () {
      final profile = parse(driverProfileJson(
        verificationState: 'VERIFIED',
        hasSubmittedDocuments: true,
      ));

      expect(profile.isVerified, isTrue);
      expect(profile.statusSummary, contains('go online'));
    });

    test('a verified online driver is told they are receiving requests', () {
      final profile = parse(driverProfileJson(
        verificationState: 'VERIFIED',
        hasSubmittedDocuments: true,
        isOnline: true,
      ));

      expect(profile.canAcceptRides, isTrue);
      expect(profile.statusSummary, contains('receiving ride requests'));
    });

    test('a document with a reference but no file says so', () {
      final profile = parse(driverProfileJson(hasSubmittedDocuments: true));
      final licence = profile.documents.first;

      expect(licence.hasReference, isTrue);
      expect(licence.hasFile, isFalse);
      expect(licence.status, 'Number given, no scan');
    });

    test('a document with nothing at all says not provided', () {
      final profile = parse(driverProfileJson(hasSubmittedDocuments: false));
      final rc = profile.documents.last;

      expect(rc.hasReference, isFalse);
      expect(rc.status, 'Not provided');
    });
  });
}
