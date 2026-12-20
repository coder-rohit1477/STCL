// Keeping a sign-in alive: refreshing the 5-minute access token, remembering
// the sign-in across launches, and ending cleanly when the refresh token dies.
//
// Driven through the real ApiClient and Session against a scripted HTTP layer.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/app.dart';
import 'package:stcl_mobile/core/api/api_client.dart';
import 'package:stcl_mobile/core/api/token_store.dart';
import 'package:stcl_mobile/core/domain/generated.dart';
import 'package:stcl_mobile/features/auth/session.dart';
import 'package:stcl_mobile/features/driver/commute/driver_commute_screen.dart';

import 'driver_commute_test.dart' show stubCommute;
import 'support/fake_api.dart';
import 'support/harness.dart';

const _old = StoredTokens(access: 'access-old', refresh: 'refresh-1');
const _expired = (401, {'detail': 'Given token not valid for any token type'});
const _refreshRefused = (401, {'detail': 'Token is invalid or expired'});

Map<String, dynamic> meJson({String role = 'DRIVER'}) => {
      'id': 'uuuuuuuu-0000-0000-0000-000000000001',
      'phone': '+919000030004',
      'full_name': 'Deepak Yadav',
      'role': role,
    };

/// A client already holding [tokens], as after a sign-in or a restore.
Future<(ApiClient, MemoryTokenStore)> signedInClient(
  FakeHttpClient fake, {
  StoredTokens tokens = _old,
}) async {
  final store = MemoryTokenStore();
  await store.write(tokens);
  final client =
      ApiClient(httpClient: fake, baseUrl: '/api/v1', tokenStore: store);
  await client.restoreSession();
  return (client, store);
}

void main() {
  group('ApiClient refresh', () {
    test('an expired access token is refreshed once and the call retried',
        () async {
      final fake = FakeHttpClient()
        ..queue('GET', '/rides/', [_expired, (200, <Object>[])])
        ..on('POST', '/auth/token/refresh/', body: {'access': 'access-new'});
      final (client, store) = await signedInClient(fake);

      expect(await client.getList('/rides/'), isEmpty);

      expect(fake.calls,
          ['GET /rides/', 'POST /auth/token/refresh/', 'GET /rides/']);
      expect(
          fake.authHeaders, ['Bearer access-old', null, 'Bearer access-new']);
      expect(fake.bodies.single, {'refresh': 'refresh-1'});
      // The new token is saved, so the next launch starts with it.
      expect((await store.read())!.access, 'access-new');
      expect((await store.read())!.refresh, 'refresh-1');
    });

    test('a rotated refresh token is kept if the backend sends one', () async {
      final fake = FakeHttpClient()
        ..queue('GET', '/rides/', [_expired, (200, <Object>[])])
        ..on('POST', '/auth/token/refresh/',
            body: {'access': 'access-new', 'refresh': 'refresh-2'});
      final (client, store) = await signedInClient(fake);

      await client.getList('/rides/');

      expect((await store.read())!.refresh, 'refresh-2');
    });

    test('calls that expire together share one refresh', () async {
      final fake = FakeHttpClient()
        ..queue('GET', '/rides/', [_expired, (200, <Object>[])])
        ..queue('GET', '/notifications/', [_expired, (200, <Object>[])])
        ..on('POST', '/auth/token/refresh/', body: {'access': 'access-new'});
      final (client, _) = await signedInClient(fake);

      await Future.wait([
        client.getList('/rides/'),
        client.getList('/notifications/'),
      ]);

      expect(
        fake.calls.where((c) => c == 'POST /auth/token/refresh/'),
        hasLength(1),
      );
    });

    test('a refused refresh token ends the session, once', () async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/', body: _expired.$2, status: 401)
        ..queue('POST', '/auth/token/refresh/', [_refreshRefused]);
      final (client, store) = await signedInClient(fake);
      var expiries = 0;
      client.onSessionExpired = () => expiries++;

      await expectLater(
        client.getList('/rides/'),
        throwsA(
            isA<ApiException>().having((e) => e.statusCode, 'statusCode', 401)),
      );

      expect(expiries, 1);
      expect(client.hasSession, isFalse);
      expect(await store.read(), isNull);
    });

    test('an unreachable server during refresh does not end the session',
        () async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/', body: _expired.$2, status: 401)
        ..unreachable('POST', '/auth/token/refresh/');
      final (client, store) = await signedInClient(fake);
      var expiries = 0;
      client.onSessionExpired = () => expiries++;

      await expectLater(
          client.getList('/rides/'), throwsA(isA<NetworkException>()));

      expect(expiries, 0);
      expect(client.hasSession, isTrue);
      expect(await store.read(), isNotNull);
    });

    test('a server error during refresh does not end the session', () async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/', body: _expired.$2, status: 401)
        ..on('POST', '/auth/token/refresh/', body: {}, status: 503);
      final (client, _) = await signedInClient(fake);
      var expiries = 0;
      client.onSessionExpired = () => expiries++;

      await expectLater(
        client.getList('/rides/'),
        throwsA(
            isA<ApiException>().having((e) => e.statusCode, 'statusCode', 503)),
      );
      expect(expiries, 0);
      expect(client.hasSession, isTrue);
    });

    test('a wrong password is not answered with a refresh', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/token/',
            body: {'detail': 'No active account'}, status: 401);
      final (client, _) = await signedInClient(fake);

      await expectLater(
        client.post('/auth/token/', {'phone': 'x', 'password': 'y'}),
        throwsA(isA<ApiException>()),
      );
      expect(fake.calls, ['POST /auth/token/']);
    });

    test('with no session, a 401 is just a 401', () async {
      final fake = FakeHttpClient()
        ..on('GET', '/rides/', body: _expired.$2, status: 401);
      final client = fakeApiClient(fake);

      await expectLater(
          client.getList('/rides/'), throwsA(isA<ApiException>()));
      expect(fake.calls, ['GET /rides/']);
    });
  });

  group('Session', () {
    test('signing in saves the tokens; signing out removes them', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/token/',
            body: {'access': 'access-a', 'refresh': 'refresh-a'})
        ..on('GET', '/auth/me/', body: meJson());
      final store = MemoryTokenStore();
      final client =
          ApiClient(httpClient: fake, baseUrl: '/api/v1', tokenStore: store);
      final session = Session(client: client);

      await session.signIn(phone: '+919000030004', password: 'pw');
      expect(session.role, Role.driver);
      expect((await store.read())!.refresh, 'refresh-a');

      await session.signOut();
      expect(session.isSignedIn, isFalse);
      expect(await store.read(), isNull);
    });

    test('a sign-in that fails after the tokens arrive keeps none', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/token/',
            body: {'access': 'access-a', 'refresh': 'refresh-a'})
        ..on('GET', '/auth/me/', body: {}, status: 500);
      final store = MemoryTokenStore();
      final session = Session(
        client:
            ApiClient(httpClient: fake, baseUrl: '/api/v1', tokenStore: store),
      );

      await session.signIn(phone: '+919000030004', password: 'pw');

      expect(session.isSignedIn, isFalse);
      expect(session.error, isNotNull);
      expect(await store.read(), isNull);
    });

    test('a saved sign-in is resumed at launch', () async {
      final fake = FakeHttpClient()..on('GET', '/auth/me/', body: meJson());
      final (client, _) = await signedInClient(fake);

      final session = Session(client: client);
      await session.restore();

      expect(session.role, Role.driver);
      expect(session.fullName, 'Deepak Yadav');
    });

    test('a saved sign-in whose access token lapsed is refreshed and resumed',
        () async {
      final fake = FakeHttpClient()
        ..queue('GET', '/auth/me/', [_expired, (200, meJson())])
        ..on('POST', '/auth/token/refresh/', body: {'access': 'access-new'});
      final (client, _) = await signedInClient(fake);

      final session = Session(client: client);
      await session.restore();

      expect(session.role, Role.driver);
    });

    test('a saved sign-in older than its refresh token says so', () async {
      final fake = FakeHttpClient()
        ..on('GET', '/auth/me/', body: _expired.$2, status: 401)
        ..queue('POST', '/auth/token/refresh/', [_refreshRefused]);
      final (client, store) = await signedInClient(fake);

      final session = Session(client: client);
      await session.restore();

      expect(session.isSignedIn, isFalse);
      expect(session.error, Session.expiredMessage);
      expect(await store.read(), isNull);
    });

    test('an unreachable backend at launch keeps the saved sign-in', () async {
      final fake = FakeHttpClient()..unreachable('GET', '/auth/me/');
      final (client, store) = await signedInClient(fake);

      final session = Session(client: client);
      await session.restore();

      expect(session.isSignedIn, isFalse);
      expect(session.restoreError, isNotNull);
      expect(await store.read(), isNotNull);
    });

    test('with nothing saved, restore does nothing and shows no loading',
        () async {
      final fake = FakeHttpClient();
      final session = Session(client: fakeApiClient(fake));
      var notified = 0;
      session.addListener(() => notified++);

      await session.restore();

      expect(session.restoring, isFalse);
      expect(notified, 0);
      expect(fake.calls, isEmpty);
    });
  });

  group('StclApp', () {
    testWidgets('opens signed in when a sign-in was saved', (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/auth/me/', body: meJson())
        ..on('GET', '/notifications/unread-count/', body: {'unread': 0});
      final (client, _) = await signedInClient(fake);

      await tester.pumpWidget(StclApp(client: client));
      await settle(tester);

      expect(find.text('STCL Driver'), findsOneWidget);
      expect(find.text('Sign in'), findsNothing);
    });

    testWidgets(
        'a session that ends on an inner screen returns to sign-in, saying why',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/auth/me/', body: meJson())
        ..on('GET', '/notifications/unread-count/', body: {'unread': 0});
      final (client, store) = await signedInClient(fake);
      await tester.pumpWidget(StclApp(client: client));
      await settle(tester);

      // A day later: every call is refused, and so is the refresh token.
      for (final path in [
        '/driver/dashboard/',
        '/driver/route/',
        '/driver/roster/'
      ]) {
        fake.on('GET', path, body: _expired.$2, status: 401);
      }
      fake.queue('POST', '/auth/token/refresh/', [_refreshRefused]);

      await tester.tap(find.byKey(const Key('open-commute-tile')));
      await tester.pumpAndSettle();

      expect(find.byType(DriverCommuteScreen), findsNothing);
      expect(find.byType(SignInScreen), findsOneWidget);
      expect(find.text(Session.expiredMessage), findsOneWidget);
      expect(await store.read(), isNull);
    });

    testWidgets('the next user never sees the last user\'s data',
        (tester) async {
      useTallSurface(tester);
      final fake = FakeHttpClient()
        ..stubDriver()
        ..on('GET', '/notifications/unread-count/', body: {'unread': 0})
        ..on('POST', '/auth/token/',
            body: {'access': 'access-a', 'refresh': 'refresh-a'})
        ..on('GET', '/auth/me/', body: meJson());
      stubCommute(fake); // Deepak runs Cab 02
      await tester.pumpWidget(StclApp(client: fakeApiClient(fake)));

      Future<void> signIn(String phone) async {
        await tester.enterText(find.byType(TextFormField).at(0), phone);
        await tester.enterText(find.byType(TextFormField).at(1), 'pw');
        await tester.tap(find.text('Sign in'));
        await settle(tester);
      }

      await signIn('+919000030004');
      await tester.tap(find.byKey(const Key('open-commute-tile')));
      await settle(tester);
      expect(find.text('Cab 02'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle(); // let the back transition finish
      await tester.tap(find.byTooltip('Sign out'));
      await settle(tester);

      // David signs in on the same device. He has no cab.
      fake.on('GET', '/auth/me/', body: {
        ...meJson(),
        'full_name': 'David Kumar',
        'phone': '+919000000202',
      });
      stubCommute(fake, withCab: false);
      await signIn('+919000000202');
      fake.latency = const Duration(milliseconds: 500);
      await tester.tap(find.byKey(const Key('open-commute-tile')));
      // The very first frame of his commute screen, before any of his own
      // data has come back: nothing of Deepak's may be on it.
      for (var frame = 0;
          frame < 5 && find.byType(DriverCommuteScreen).evaluate().isEmpty;
          frame++) {
        await tester.pump();
      }
      expect(find.byType(DriverCommuteScreen), findsOneWidget);
      expect(find.text('Cab 02', skipOffstage: false), findsNothing);
      expect(find.text('Pooja Tiwari', skipOffstage: false), findsNothing);

      await tester.pump(const Duration(seconds: 1));
      await settle(tester);
      expect(find.text('No cab assigned yet'), findsOneWidget);
    });

    testWidgets('an unreachable backend at launch offers Retry, which resumes',
        (tester) async {
      final fake = FakeHttpClient()
        ..stubDriver()
        ..unreachable('GET', '/auth/me/')
        ..on('GET', '/notifications/unread-count/', body: {'unread': 0});
      final (client, _) = await signedInClient(fake);
      await tester.pumpWidget(StclApp(client: client));
      await settle(tester);

      expect(find.byKey(const Key('restore-retry')), findsOneWidget);

      // The backend comes back.
      fake
        ..reachable('GET', '/auth/me/')
        ..on('GET', '/auth/me/', body: meJson());
      await tester.tap(find.byKey(const Key('restore-retry')));
      await settle(tester);

      expect(find.text('STCL Driver'), findsOneWidget);
    });
  });
}
