import 'dart:convert';

import 'package:http/http.dart' as http;

import '../config.dart';

/// Thrown when the backend returns a non-2xx response.
class ApiException implements Exception {
  ApiException(this.statusCode, this.message, [this.body]);

  final int statusCode;
  final String message;
  final Object? body;

  @override
  String toString() => 'ApiException($statusCode): $message';
}

/// Minimal JSON client for the STCL backend.
///
/// Phase 0 keeps this to a base URL, bearer-token injection and error shaping.
/// Feature-specific calls are added in later phases.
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
    final response = await _http.get(
      Uri.parse('$_baseUrl$path'),
      headers: _headers,
    );
    return _decode(response, 'GET', path);
  }

  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> payload,
  ) async {
    final response = await _http.post(
      Uri.parse('$_baseUrl$path'),
      headers: _headers,
      body: jsonEncode(payload),
    );
    return _decode(response, 'POST', path);
  }

  Map<String, dynamic> _decode(
    http.Response response,
    String method,
    String path,
  ) {
    final decoded = response.body.isEmpty
        ? <String, dynamic>{}
        : jsonDecode(response.body) as Map<String, dynamic>;

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        response.statusCode,
        '$method $path failed with ${response.statusCode}',
        decoded,
      );
    }
    return decoded;
  }

  void dispose() => _http.close();
}
