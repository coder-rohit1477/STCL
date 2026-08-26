import 'api_client.dart';

/// Backend health snapshot, used by the Phase 0 connectivity screen.
class HealthStatus {
  const HealthStatus({
    required this.status,
    required this.database,
    required this.demoMode,
    required this.contractVersion,
    required this.integrations,
  });

  factory HealthStatus.fromJson(Map<String, dynamic> json) {
    final integrations =
        (json['integrations'] as Map<String, dynamic>? ?? const {})
            .map((key, value) => MapEntry(key, value as String));
    return HealthStatus(
      status: json['status'] as String,
      database: json['database'] as String,
      demoMode: json['demo_mode'] as bool? ?? false,
      contractVersion: json['contract_version'] as String? ?? 'unknown',
      integrations: integrations,
    );
  }

  final String status;
  final String database;
  final bool demoMode;
  final String contractVersion;
  final Map<String, String> integrations;

  bool get isHealthy => status == 'ok';
}

Future<HealthStatus> fetchHealth(ApiClient client) async {
  final json = await client.get('/health/');
  return HealthStatus.fromJson(json);
}
