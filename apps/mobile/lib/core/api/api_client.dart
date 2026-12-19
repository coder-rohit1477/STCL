import 'dart:convert';

import 'package:http/http.dart' as http;

import '../config.dart';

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
class ApiClient {
  ApiClient({http.Client? httpClient, String? baseUrl})
      : _http = httpClient ?? http.Client(),
        _baseUrl = baseUrl ?? AppConfig.apiBaseUrl;

  final http.Client _http;
  final String _baseUrl;

  String? _accessToken;

  void setAccessToken(String? token) => _accessToken = token;

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        if (_accessToken != null) 'Authorization': 'Bearer $_accessToken',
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
    final uri = Uri.parse('$_baseUrl$path');
    final http.Response response;
    try {
      response = switch (method) {
        'POST' => await _http.post(
            uri,
            headers: _headers,
            body: jsonEncode(payload ?? const <String, dynamic>{}),
          ),
        'DELETE' => await _http.delete(
            uri,
            headers: _headers,
            body: payload == null ? null : jsonEncode(payload),
          ),
        _ => await _http.get(uri, headers: _headers),
      };
    } on http.ClientException catch (error) {
      // Covers an unreachable server on every platform: package:http wraps a
      // native SocketException in a ClientException, and the browser client
      // throws one directly. Not importing dart:io keeps the web build working.
      throw NetworkException(error);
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

  Map<String, dynamic> _asMap(Object? decoded, String method, String path) {
    if (decoded == null) return <String, dynamic>{};
    if (decoded is Map<String, dynamic>) return decoded;
    throw ApiException(200, '$method $path did not return an object', decoded);
  }

  void dispose() => _http.close();
}
