import 'package:shared_preferences/shared_preferences.dart';

/// The two JWTs a signed-in user holds.
///
/// The access token is short-lived (5 minutes by default) and goes on every
/// request; the refresh token lives a day and is only ever sent to
/// `/auth/token/refresh/` to get a new access token.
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

/// Tokens in `shared_preferences`: app-private storage on a phone, the site's
/// localStorage in a browser (the same place the web panel keeps its own).
///
/// Not the platform keychain: `flutter_secure_storage` needs Android and iOS
/// setup that cannot be built or verified on the development machine, and
/// shipping storage nobody has run would be worse than stating the trade-off.
/// The refresh token is the sensitive one; it expires after a day.
class PrefsTokenStore implements TokenStore {
  PrefsTokenStore(this._prefs);

  static Future<PrefsTokenStore> open() async =>
      PrefsTokenStore(await SharedPreferences.getInstance());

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
