import 'dart:convert';

import 'package:http/http.dart' as http;

import '../config.dart';
import 'token_store.dart';

/// Thrown when the backend returns a non-2xx response.
class ApiException implements Exception {
  ApiException(this.statusCode, this.message, [this.body]);

  final int statusCode;
  final String message;
  final Object? body;

  /// A message safe to put in front of a user.
  ///
  /// Prefers the backend's own wording (DRF puts it in `detail`, or under the
  /// offending field name) and falls back to a generic line per status code.
  /// Never surfaces a stack trace or a raw payload.
  String get userMessage {
    final fromBody = _messageFromBody(body);
    if (fromBody != null) return fromBody;

    return switch (statusCode) {
      400 =>
        'Some of those details were not valid. Please check and try again.',
      401 => 'Your session has expired. Please sign in again.',
      403 => 'You are not allowed to do that.',
      404 => 'That was not found. It may have been cancelled or taken.',
      409 => 'That is no longer possible — please refresh and try again.',
      >= 500 => 'The STCL server had a problem. Please try again shortly.',
      _ => 'Something went wrong. Please try again.',
    };
  }

  static String? _messageFromBody(Object? body) {
    if (body is String && body.trim().isNotEmpty) return body;
    if (body is List && body.isNotEmpty) return _messageFromBody(body.first);
    if (body is Map) {
      for (final key in const ['detail', 'non_field_errors']) {
        final value = body[key];
        final message = _messageFromBody(value);
        if (message != null) return message;
      }
      // Fall back to the first field error, e.g. {"scheduled_for": [...]}.
      for (final value in body.values) {
        final message = _messageFromBody(value);
        if (message != null) return message;
      }
    }
    return null;
  }

  @override
  String toString() => 'ApiException($statusCode): $message';
}

/// Thrown when the backend could not be reached at all.
class NetworkException implements Exception {
  NetworkException([this.cause]);

  final Object? cause;

  String get userMessage =>
      'Could not reach STCL. Check your connection and try again.';

  @override
  String toString() => 'NetworkException: $cause';
}

/// JSON client for the STCL backend.
///
/// Handles the base URL, bearer-token injection, JSON decoding and error
/// shaping. Feature calls live in repositories (see `features/rides`).
///
/// It also keeps the session alive. An access token lasts five minutes, so a
/// 401 on an authenticated call is first treated as "expired": the client
/// swaps its refresh token for a new access token **once** and retries the
/// call. Concurrent 401s share that one refresh. Only when the refresh token
/// itself is refused does the session end, through [onSessionExpired]. The
/// web panel follows the same rule (`apps/admin/src/api/client.ts`).
class ApiClient {
  ApiClient({
    http.Client? httpClient,
    String? baseUrl,
    TokenStore? tokenStore,
    this.revokeTimeout = const Duration(seconds: 5),
  })  : _http = httpClient ?? http.Client(),
        _baseUrl = baseUrl ?? AppConfig.apiBaseUrl,
        _store = tokenStore ?? MemoryTokenStore();

  /// How long [signOut] waits for the server to confirm the revocation.
  final Duration revokeTimeout;

  final http.Client _http;
  final String _baseUrl;
  final TokenStore _store;

  String? _accessToken;
  String? _refreshToken;
  Future<bool>? _refreshing;

  /// Called when the session ends because the refresh token was refused:
  /// expired after a day, or revoked. Not called on a network failure, which
  /// says nothing about the session, nor on a sign-out the user asked for.
  void Function()? onSessionExpired;

  /// True while the client holds tokens, whether or not they are still valid.
  bool get hasSession => _refreshToken != null;

  /// The current access token, for the one caller that cannot use a header:
  /// the live tracking socket sends it as its first message.
  String? get accessToken => _accessToken;

  /// The WebSocket URL for an API [path]: the API base with http(s) swapped
  /// for ws(s), so the socket always follows the configured server.
  Uri liveUri(String path) {
    final base = Uri.parse('$_baseUrl$path');
    return base.replace(scheme: base.scheme == 'https' ? 'wss' : 'ws');
  }

  /// Get a fresh access token, as a 401 would. True with one in hand. If the
  /// refresh token is refused the session ends, exactly as on a 401. A network
  /// failure throws: it says nothing about the session.
  Future<bool> renewAccess() async {
    final session = _refreshToken;
    if (session == null) return false;
    final renewed = await _refreshAccess();
    if (!renewed && _refreshToken == session) {
      await endSession();
      onSessionExpired?.call();
    }
    return renewed;
  }

  /// Hold a freshly issued pair and save it for the next launch.
  Future<void> startSession({
    required String access,
    required String refresh,
  }) async {
    _accessToken = access;
    _refreshToken = refresh;
    await _store.write(StoredTokens(access: access, refresh: refresh));
  }

  /// Load the pair saved by an earlier launch. True if there was one.
  ///
  /// The tokens are not checked here: the first call made with them will
  /// refresh or end the session, exactly as it would mid-session.
  Future<bool> restoreSession() async {
    final tokens = await _store.read();
    if (tokens == null) return false;
    _accessToken = tokens.access;
    _refreshToken = tokens.refresh;
    return true;
  }

  /// Forget the tokens, here and on disk.
  Future<void> endSession() async {
    _accessToken = null;
    _refreshToken = null;
    await _store.clear();
  }

  /// Sign out on purpose: forget the tokens, then revoke the refresh token
  /// on the server so a copy of it (a backup, a lost phone) stops working.
  ///
  /// The tokens go first, so signing out never waits on the network. The
  /// revocation is best effort and gives up after [revokeTimeout]: offline,
  /// the token simply expires on its own.
  Future<void> signOut() async {
    final refresh = _refreshToken;
    await endSession();
    if (refresh == null) return;
    try {
      await _request('POST', '/auth/logout/', {'refresh': refresh}, null)
          .timeout(revokeTimeout);
    } catch (_) {
      // Unreachable or slow: the local sign-out has already happened.
    }
  }

  Map<String, String> _headers(String? access) => {
        'Content-Type': 'application/json',
        if (access != null) 'Authorization': 'Bearer $access',
      };

  Future<Map<String, dynamic>> get(String path) async {
    final decoded = await _send('GET', path);
    return _asMap(decoded, 'GET', path);
  }

  /// GET a JSON array endpoint (ride lists, request queues).
  Future<List<Map<String, dynamic>>> getList(String path) async {
    final decoded = await _send('GET', path);
    if (decoded is! List) {
      throw ApiException(200, 'GET $path did not return a list', decoded);
    }
    return decoded.cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> post(
    String path, [
    Map<String, dynamic>? payload,
  ]) async {
    final decoded = await _send('POST', path, payload);
    return _asMap(decoded, 'POST', path);
  }

  /// DELETE returning the updated resource, or an empty map for 204.
  Future<Map<String, dynamic>> delete(
    String path, [
    Map<String, dynamic>? payload,
  ]) async {
    final decoded = await _send('DELETE', path, payload);
    return _asMap(decoded, 'DELETE', path);
  }

  Future<Object?> _send(
    String method,
    String path, [
    Map<String, dynamic>? payload,
  ]) async {
    final sentWith = _accessToken;
    var response = await _request(method, path, payload, sentWith);

    if (response.statusCode == 401 && sentWith != null && !_isAuthPath(path)) {
      final session = _refreshToken;
      // Another call may already have refreshed while this one was in flight;
      // then the new token is simply used, with no second refresh.
      final renewed = _accessToken != sentWith && _accessToken != null
          ? true
          : await _refreshAccess();
      if (renewed) {
        response = await _request(method, path, payload, _accessToken);
      } else if (session != null && _refreshToken == session) {
        // Refused, and not because the user signed out meanwhile.
        await endSession();
        onSessionExpired?.call();
      }
    }

    Object? decoded;
    if (response.body.isNotEmpty) {
      try {
        decoded = jsonDecode(response.body);
      } on FormatException {
        // A non-JSON body (an HTML error page) is never shown to the user.
        decoded = null;
      }
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        response.statusCode,
        '$method $path failed with ${response.statusCode}',
        decoded,
      );
    }
    return decoded;
  }

  Future<http.Response> _request(
    String method,
    String path,
    Map<String, dynamic>? payload,
    String? access,
  ) async {
    final uri = Uri.parse('$_baseUrl$path');
    final headers = _headers(access);
    try {
      return switch (method) {
        'POST' => await _http.post(
            uri,
            headers: headers,
            body: jsonEncode(payload ?? const <String, dynamic>{}),
          ),
        'DELETE' => await _http.delete(
            uri,
            headers: headers,
            body: payload == null ? null : jsonEncode(payload),
          ),
        _ => await _http.get(uri, headers: headers),
      };
    } on http.ClientException catch (error) {
      // Covers an unreachable server on every platform: package:http wraps a
      // native SocketException in a ClientException, and the browser client
      // throws one directly. Not importing dart:io keeps the web build working.
      throw NetworkException(error);
    }
  }

  /// Sign-in and refresh answer 401 for wrong credentials or a dead refresh
  /// token; refreshing in response to those would loop.
  static bool _isAuthPath(String path) => path.startsWith('/auth/token/');

  /// One refresh at a time: every caller waiting on a 401 shares it.
  Future<bool> _refreshAccess() =>
      _refreshing ??= _doRefresh().whenComplete(() => _refreshing = null);

  /// True with a new access token in hand; false if the refresh token was
  /// refused. A network failure or a server error throws instead, because
  /// neither means the session is over.
  Future<bool> _doRefresh() async {
    final refresh = _refreshToken;
    if (refresh == null) return false;

    final response = await _request(
      'POST',
      '/auth/token/refresh/',
      {'refresh': refresh},
      null,
    );
    if (_refreshToken != refresh) return false; // signed out meanwhile
    if (response.statusCode == 401 || response.statusCode == 400) return false;
    if (response.statusCode != 200) {
      throw ApiException(
        response.statusCode,
        'POST /auth/token/refresh/ failed with ${response.statusCode}',
      );
    }

    final body = jsonDecode(response.body) as Map<String, dynamic>;
    final access = body['access'] as String;
    // Present only if the backend rotates refresh tokens; kept if it does.
    final rotated = body['refresh'] as String? ?? refresh;
    await startSession(access: access, refresh: rotated);
    return true;
  }

  Map<String, dynamic> _asMap(Object? decoded, String method, String path) {
    if (decoded == null) return <String, dynamic>{};
    if (decoded is Map<String, dynamic>) return decoded;
    throw ApiException(200, '$method $path did not return an object', decoded);
  }

  void dispose() => _http.close();
}
