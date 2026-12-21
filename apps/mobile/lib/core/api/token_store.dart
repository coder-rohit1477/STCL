import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The two JWTs a signed-in user holds.
///
/// The access token is short-lived (5 minutes by default) and goes on every
/// request; the refresh token is single use: `/auth/token/refresh/` swaps it
/// for a new pair, and `/auth/logout/` revokes it.
class StoredTokens {
  const StoredTokens({required this.access, required this.refresh});

  final String access;
  final String refresh;
}

/// Where the app keeps its tokens between launches.
abstract class TokenStore {
  Future<StoredTokens?> read();
  Future<void> write(StoredTokens tokens);
  Future<void> clear();
}

/// The store for this platform: the OS keychain on a phone, localStorage in a
/// browser.
///
/// The browser keeps `shared_preferences` on purpose. "Secure storage" on the
/// web encrypts with a key kept in the same localStorage, which protects
/// nothing, and needs WebCrypto, which browsers withhold from plain-http
/// addresses such as a laptop serving the demo over the LAN. There the
/// protection is the server's: refresh tokens are single use and revocable.
Future<TokenStore> openTokenStore() async {
  final prefs = await SharedPreferences.getInstance();
  if (kIsWeb) return PrefsTokenStore(prefs);
  return SecureTokenStore.open(prefs: prefs);
}

/// Tokens in the platform's secure store: the iOS Keychain, and on Android
/// storage encrypted with a key held by the Android Keystore.
///
/// Two things happen on first use:
///
/// - **Moving in.** Tokens saved by an earlier version in plain
///   `shared_preferences` are moved here and deleted there, so an update
///   neither signs anyone out nor leaves a copy behind.
/// - **Starting clean after a reinstall.** iOS keeps Keychain items when an
///   app is deleted, so a reinstall would silently resume the old session.
///   `shared_preferences` *is* wiped on uninstall, so a marker kept there says
///   whether this install has run before; without it the store is cleared.
class SecureTokenStore implements TokenStore {
  SecureTokenStore(this._storage);

  /// Open the store, moving in old tokens and clearing a previous install's.
  static Future<SecureTokenStore> open({
    required SharedPreferences prefs,
    FlutterSecureStorage storage = defaultStorage,
  }) async {
    final store = SecureTokenStore(storage);
    if (prefs.getBool(_installedKey) != true) {
      await store.clear(); // a previous install's Keychain items
      final legacy = await PrefsTokenStore(prefs).read();
      if (legacy != null) await store.write(legacy);
      await PrefsTokenStore(prefs).clear();
      await prefs.setBool(_installedKey, true);
    }
    return store;
  }

  /// Readable only while the phone is unlocked, and never carried to another
  /// device by a backup or a device transfer.
  static const defaultStorage = FlutterSecureStorage(
    iOptions: IOSOptions(
      accessibility: KeychainAccessibility.unlocked_this_device,
    ),
  );

  static const _installedKey = 'stcl.mobile.secureStore.installed';
  static const _accessKey = 'stcl.mobile.accessToken';
  static const _refreshKey = 'stcl.mobile.refreshToken';

  final FlutterSecureStorage _storage;

  @override
  Future<StoredTokens?> read() async {
    final access = await _storage.read(key: _accessKey);
    final refresh = await _storage.read(key: _refreshKey);
    if (access == null || refresh == null) return null;
    return StoredTokens(access: access, refresh: refresh);
  }

  @override
  Future<void> write(StoredTokens tokens) async {
    await _storage.write(key: _accessKey, value: tokens.access);
    await _storage.write(key: _refreshKey, value: tokens.refresh);
  }

  @override
  Future<void> clear() async {
    await _storage.delete(key: _accessKey);
    await _storage.delete(key: _refreshKey);
  }
}

/// Tokens in `shared_preferences`: the site's localStorage in a browser (the
/// same place the web panel keeps its own). On a phone, only the old home of
/// tokens that [SecureTokenStore] moves out of.
class PrefsTokenStore implements TokenStore {
  PrefsTokenStore(this._prefs);

  static const _accessKey = 'stcl.mobile.accessToken';
  static const _refreshKey = 'stcl.mobile.refreshToken';

  final SharedPreferences _prefs;

  @override
  Future<StoredTokens?> read() async {
    final access = _prefs.getString(_accessKey);
    final refresh = _prefs.getString(_refreshKey);
    if (access == null || refresh == null) return null;
    return StoredTokens(access: access, refresh: refresh);
  }

  @override
  Future<void> write(StoredTokens tokens) async {
    await _prefs.setString(_accessKey, tokens.access);
    await _prefs.setString(_refreshKey, tokens.refresh);
  }

  @override
  Future<void> clear() async {
    await _prefs.remove(_accessKey);
    await _prefs.remove(_refreshKey);
  }
}

/// Keeps tokens for the life of the process only. Used by tests, and as the
/// fallback when no persistent store is given.
class MemoryTokenStore implements TokenStore {
  StoredTokens? _tokens;

  @override
  Future<StoredTokens?> read() async => _tokens;

  @override
  Future<void> write(StoredTokens tokens) async => _tokens = tokens;

  @override
  Future<void> clear() async => _tokens = null;
}
