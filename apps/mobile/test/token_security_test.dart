// Where the app keeps its tokens, and signing out for real.
//
// On a phone the tokens live in the OS keychain (SecureTokenStore); signing
// out revokes the refresh token on the server, not just on the device.

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:stcl_mobile/core/api/api_client.dart';
import 'package:stcl_mobile/core/api/token_store.dart';
import 'package:stcl_mobile/features/auth/session.dart';

import 'support/fake_api.dart';

const _accessKey = 'stcl.mobile.accessToken';
const _refreshKey = 'stcl.mobile.refreshToken';
const _installed = 'stcl.mobile.secureStore.installed';
const _pair = StoredTokens(access: 'access-1', refresh: 'refresh-1');

/// Both stores as a fresh launch finds them.
Future<SharedPreferences> launchWith({
  Map<String, Object> prefs = const {},
  Map<String, String> keychain = const {},
}) async {
  SharedPreferences.setMockInitialValues(prefs);
  FlutterSecureStorage.setMockInitialValues(Map.of(keychain));
  return SharedPreferences.getInstance();
}

Future<String?> inKeychain(String key) =>
    const FlutterSecureStorage().read(key: key);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('SecureTokenStore', () {
    test('keeps and forgets a token pair', () async {
      final store = await SecureTokenStore.open(prefs: await launchWith());

      await store.write(_pair);
      expect((await store.read())!.refresh, 'refresh-1');
      await store.clear();
      expect(await store.read(), isNull);
    });

    test(
        'an update moves saved tokens into the keychain and deletes the '
        'plain copy, so nobody is signed out and no copy is left', () async {
      final prefs = await launchWith(
        prefs: {_accessKey: 'access-old', _refreshKey: 'refresh-old'},
      );

      final store = await SecureTokenStore.open(prefs: prefs);

      expect((await store.read())!.refresh, 'refresh-old');
      expect(prefs.getString(_accessKey), isNull);
      expect(prefs.getString(_refreshKey), isNull);
      expect(prefs.getBool(_installed), isTrue);
    });

    test('a reinstall starts signed out, though iOS kept the keychain items',
        () async {
      // Uninstalling wiped shared_preferences (and the marker), not the
      // keychain.
      final prefs = await launchWith(
        keychain: {_accessKey: 'access-prev', _refreshKey: 'refresh-prev'},
      );

      final store = await SecureTokenStore.open(prefs: prefs);

      expect(await store.read(), isNull);
      expect(await inKeychain(_refreshKey), isNull);
    });

    test('an ordinary launch keeps the session', () async {
      final prefs = await launchWith(
        prefs: {_installed: true},
        keychain: {_accessKey: 'access-1', _refreshKey: 'refresh-1'},
      );

      final store = await SecureTokenStore.open(prefs: prefs);

      expect((await store.read())!.access, 'access-1');
    });

    test('tokens are never written to shared_preferences', () async {
      final prefs = await launchWith();
      final store = await SecureTokenStore.open(prefs: prefs);
      await store.write(_pair);

      expect(prefs.getString(_accessKey), isNull);
      expect(prefs.getString(_refreshKey), isNull);
      expect(await inKeychain(_refreshKey), 'refresh-1');
    });

    test('keychain items stay on this device and need it unlocked', () {
      final options = SecureTokenStore.defaultStorage.iOptions;
      expect(
        options.accessibility,
        KeychainAccessibility.unlocked_this_device,
      );
      expect(options.synchronizable, isFalse);
    });
  });

  group('signing out', () {
    Future<(ApiClient, MemoryTokenStore)> signedIn(
      FakeHttpClient fake, {
      Duration revokeTimeout = const Duration(seconds: 5),
    }) async {
      final store = MemoryTokenStore();
      await store.write(_pair);
      final client = ApiClient(
        httpClient: fake,
        baseUrl: '/api/v1',
        tokenStore: store,
        revokeTimeout: revokeTimeout,
      );
      await client.restoreSession();
      return (client, store);
    }

    test('revokes the refresh token on the server', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/logout/', body: {}, status: 204);
      final (client, store) = await signedIn(fake);

      await client.signOut();

      expect(fake.calls, contains('POST /auth/logout/'));
      expect(fake.bodies.last, {'refresh': 'refresh-1'});
      expect(client.hasSession, isFalse);
      expect(await store.read(), isNull);
    });

    test('forgets the tokens before the server answers', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/logout/', body: {}, status: 204)
        ..latency = const Duration(milliseconds: 50);
      final (client, store) = await signedIn(fake);

      final done = client.signOut();
      await Future<void>.delayed(Duration.zero);
      expect(client.hasSession, isFalse);
      expect(await store.read(), isNull);
      await done;
    });

    test('still signs out when the server cannot be reached', () async {
      final fake = FakeHttpClient()..unreachable('POST', '/auth/logout/');
      final (client, store) = await signedIn(fake);

      await client.signOut();

      expect(client.hasSession, isFalse);
      expect(await store.read(), isNull);
    });

    test('gives up on a server that never answers', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/logout/', body: {}, status: 204)
        ..latency = const Duration(seconds: 30);
      final (client, _) = await signedIn(
        fake,
        revokeTimeout: const Duration(milliseconds: 100),
      );

      final clock = Stopwatch()..start();
      await client.signOut();
      expect(clock.elapsed, lessThan(const Duration(seconds: 2)));
      expect(client.hasSession, isFalse);
    });

    test('with no session, sends nothing', () async {
      final fake = FakeHttpClient();
      final client = ApiClient(httpClient: fake, baseUrl: '/api/v1');

      await client.signOut();
      expect(fake.calls, isEmpty);
    });

    test('the Sign out button revokes the session on the server', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/logout/', body: {}, status: 204);
      final (client, _) = await signedIn(fake);

      await Session(client: client).signOut();
      expect(fake.calls.where((c) => c == 'POST /auth/logout/'), hasLength(1));
    });

    test('a session the server already ended is not revoked again', () async {
      // The refresh token was refused: the server has ended this session, and
      // the app only has to forget it.
      final fake = FakeHttpClient()
        ..on('GET', '/auth/me/', body: {'detail': 'expired'}, status: 401)
        ..on('POST', '/auth/token/refresh/',
            body: {'detail': 'Token is invalid or expired'}, status: 401);
      final (client, _) = await signedIn(fake);
      final session = Session(client: client);

      await expectLater(client.get('/auth/me/'), throwsA(isA<ApiException>()));
      expect(client.hasSession, isFalse);
      expect(session.isSignedIn, isFalse);
      expect(fake.calls, isNot(contains('POST /auth/logout/')));
    });
  });
}
