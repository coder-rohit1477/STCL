// Filing a complaint, and reading the administrator's answer.
//
// The invariant these tests protect at the client edge: the app has no way to
// change a complaint's state. It files one and re-reads it — resolving is the
// administrator's job, and reporting a problem never touches the ride.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/features/complaints/complaints_screen.dart';
import 'package:stcl_mobile/features/complaints/models/complaint.dart';
import 'package:stcl_mobile/features/student/student_home.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

/// StudentHome is a scaffold *body*, so it needs a Material ancestor.
class _StudentScaffold extends StatelessWidget {
  const _StudentScaffold();

  @override
  Widget build(BuildContext context) => const Scaffold(body: StudentHome());
}

void main() {
  group('ComplaintsScreen', () {
    testWidgets('shows an empty state when nothing has been reported',
        (tester) async {
      final fake = FakeHttpClient()..stubComplaints(const []);

      await pumpScreen(tester, const ComplaintsScreen(), fake: fake);

      expect(find.text('Nothing reported'), findsOneWidget);
    });

    testWidgets('lists a complaint with its state', (tester) async {
      final fake = FakeHttpClient()
        ..stubComplaints([complaintJson(state: 'IN_REVIEW')]);

      await pumpScreen(tester, const ComplaintsScreen(), fake: fake);

      expect(find.text('Driver took a long detour'), findsOneWidget);
      expect(find.text('In review'), findsOneWidget);
    });

    testWidgets("shows the administrator's response once there is one",
        (tester) async {
      final fake = FakeHttpClient()
        ..stubComplaints([
          complaintJson(
            state: 'RESOLVED',
            adminResponse: 'We have spoken to the driver.',
            handledByName: 'Asha Menon',
          ),
        ]);

      await pumpScreen(tester, const ComplaintsScreen(), fake: fake);

      expect(find.text('Response from STCL'), findsOneWidget);
      expect(find.text('We have spoken to the driver.'), findsOneWidget);
      expect(find.text('— Asha Menon'), findsOneWidget);
    });

    testWidgets('shows the ride a complaint is about', (tester) async {
      final fake = FakeHttpClient()
        ..stubComplaints([
          complaintJson(
            rideId: 'aaaaaaaa-0000-0000-0000-000000000001',
            rideSummary: 'MUJ — Main Gate → Vaishali Nagar',
          ),
        ]);

      await pumpScreen(tester, const ComplaintsScreen(), fake: fake);

      expect(find.text('MUJ — Main Gate → Vaishali Nagar'), findsOneWidget);
    });

    testWidgets('offers no control that resolves a complaint', (tester) async {
      final fake = FakeHttpClient()
        ..stubComplaints([complaintJson(state: 'OPEN')]);

      await pumpScreen(tester, const ComplaintsScreen(), fake: fake);

      // Working a complaint belongs to the admin panel. Nothing on this screen
      // does it, and there is no repository method that could.
      expect(find.text('Resolve'), findsNothing);
      expect(find.text('Dismiss'), findsNothing);
      expect(find.text('Start reviewing'), findsNothing);
    });
  });

  group('RaiseComplaintScreen', () {
    testWidgets('files a complaint with a subject and a description',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubComplaints(const [])
        ..on('POST', '/complaints/', body: complaintJson());

      useTallSurface(tester);
      await pumpScreen(tester, const RaiseComplaintScreen(), fake: fake);

      await tester.enterText(
        find.byKey(const Key('complaint-subject-field')),
        'Driver was rude',
      );
      await tester.enterText(
        find.byKey(const Key('complaint-description-field')),
        'He shouted at me about the pickup point.',
      );
      await tester.tap(find.byKey(const Key('submit-complaint-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/complaints/'), isTrue);
      final body = fake.bodies.last;
      expect(body['subject'], 'Driver was rude');
      expect(body['description'], 'He shouted at me about the pickup point.');
    });

    testWidgets('attaches the ride when opened from a ride', (tester) async {
      final fake = FakeHttpClient()
        ..stubComplaints(const [])
        ..on('POST', '/complaints/', body: complaintJson());

      await pumpScreen(
        tester,
        const RaiseComplaintScreen(
          rideId: 'aaaaaaaa-0000-0000-0000-000000000001',
          rideSummary: 'MUJ — Main Gate → Vaishali Nagar',
        ),
        fake: fake,
      );

      expect(
        find.textContaining('About: MUJ — Main Gate → Vaishali Nagar'),
        findsOneWidget,
      );

      await tester.enterText(
        find.byKey(const Key('complaint-subject-field')),
        'Long detour',
      );
      await tester.enterText(
        find.byKey(const Key('complaint-description-field')),
        'We went via Ajmer Road.',
      );
      await tester.tap(find.byKey(const Key('submit-complaint-button')));
      await settle(tester);

      expect(
        fake.bodies.last['ride_id'],
        'aaaaaaaa-0000-0000-0000-000000000001',
      );
    });

    testWidgets('sends no state — every complaint starts OPEN server-side',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubComplaints(const [])
        ..on('POST', '/complaints/', body: complaintJson());

      useTallSurface(tester);
      await pumpScreen(tester, const RaiseComplaintScreen(), fake: fake);

      await tester.enterText(
        find.byKey(const Key('complaint-subject-field')),
        'Something',
      );
      await tester.enterText(
        find.byKey(const Key('complaint-description-field')),
        'Anything',
      );
      await tester.tap(find.byKey(const Key('submit-complaint-button')));
      await settle(tester);

      expect(fake.bodies.last.containsKey('state'), isFalse);
    });

    testWidgets('refuses an empty report', (tester) async {
      final fake = FakeHttpClient()
        ..stubComplaints(const [])
        ..on('POST', '/complaints/', body: complaintJson());

      useTallSurface(tester);
      await pumpScreen(tester, const RaiseComplaintScreen(), fake: fake);

      await tester.tap(find.byKey(const Key('submit-complaint-button')));
      await settle(tester);

      expect(fake.wasCalled('POST', '/complaints/'), isFalse);
      expect(find.text('Give your report a short title'), findsOneWidget);
      expect(find.text('Describe what happened'), findsOneWidget);
    });

    testWidgets('says that reporting a problem does not change the ride',
        (tester) async {
      final fake = FakeHttpClient()..stubComplaints(const []);

      useTallSurface(tester);
      await pumpScreen(tester, const RaiseComplaintScreen(), fake: fake);

      expect(
        find.textContaining('does not change the ride'),
        findsOneWidget,
      );
    });
  });

  group('StudentHome', () {
    testWidgets('offers a way to report a problem', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent()
        ..on('GET', '/subscriptions/active/',
            body: {'detail': 'No active plan.'}, status: 404)
        ..on('GET', '/payments/', body: const []);

      useTallSurface(tester);
      await pumpScreen(tester, const _StudentScaffold(), fake: fake);

      expect(find.byKey(const Key('complaints-action')), findsOneWidget);
      expect(find.text('Report a problem'), findsOneWidget);
    });

    testWidgets('counts open complaints on the tile', (tester) async {
      final fake = FakeHttpClient()
        ..stubStudent()
        ..stubComplaints([
          complaintJson(state: 'OPEN'),
          complaintJson(
            id: 'cccccccc-0000-0000-0000-000000000002',
            state: 'RESOLVED',
            adminResponse: 'Sorted.',
          ),
        ])
        ..on('GET', '/subscriptions/active/',
            body: {'detail': 'No active plan.'}, status: 404)
        ..on('GET', '/payments/', body: const []);

      useTallSurface(tester);
      await pumpScreen(tester, const _StudentScaffold(), fake: fake);

      expect(find.text('1 open · 1 answered'), findsOneWidget);
    });
  });

  group('Complaint model', () {
    test('an OPEN complaint is open', () {
      final complaint = Complaint.fromJson(complaintJson(state: 'OPEN'));

      expect(complaint.isOpen, isTrue);
      expect(complaint.hasResponse, isFalse);
      expect(complaint.isAboutARide, isFalse);
    });

    test('an IN_REVIEW complaint is still open', () {
      expect(Complaint.fromJson(complaintJson(state: 'IN_REVIEW')).isOpen,
          isTrue);
    });

    test('a RESOLVED complaint is closed and carries the response', () {
      final complaint = Complaint.fromJson(
        complaintJson(state: 'RESOLVED', adminResponse: 'Sorted.'),
      );

      expect(complaint.isOpen, isFalse);
      expect(complaint.hasResponse, isTrue);
      expect(complaint.adminResponse, 'Sorted.');
      expect(complaint.resolvedAt, isNotNull);
    });

    test('a DISMISSED complaint is closed', () {
      expect(Complaint.fromJson(complaintJson(state: 'DISMISSED')).isOpen,
          isFalse);
    });

    test('a complaint about a ride carries its summary', () {
      final complaint = Complaint.fromJson(complaintJson(
        rideId: 'aaaaaaaa-0000-0000-0000-000000000001',
        rideSummary: 'A → B',
      ));

      expect(complaint.isAboutARide, isTrue);
      expect(complaint.rideSummary, 'A → B');
    });
  });
}
