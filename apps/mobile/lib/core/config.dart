/// Build-time configuration, supplied via --dart-define.
///
/// See .env.example for the values to pass on each host.
class AppConfig {
  const AppConfig._();

  /// Backend base URL. Defaults to the iOS-simulator-friendly loopback address.
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://127.0.0.1:8000/api/v1',
  );

  static const String googleMapsApiKey = String.fromEnvironment(
    'GOOGLE_MAPS_API_KEY',
    defaultValue: '',
  );

  /// True when no live Maps key is present, so the UI can show a demo map.
  static bool get mapsInDemoMode => googleMapsApiKey.isEmpty;
}
