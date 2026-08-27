import '../../core/api/api_client.dart';
import 'models/sos.dart';

/// Emergency (SOS) backend calls.
class SafetyRepository {
  SafetyRepository(this._client);

  final ApiClient _client;

  /// Trigger the SOS button.
  ///
  /// The backend attaches the caller's active ride and fans out to emergency
  /// contacts, guardians and admins. It does **not** change the ride.
  Future<SosEvent> raise({
    required String latitude,
    required String longitude,
    String note = '',
    bool attachActiveRide = true,
  }) async =>
      SosEvent.fromJson(
        await _client.post('/sos/trigger/', {
          'latitude': latitude,
          'longitude': longitude,
          'note': note,
          'attach_active_ride': attachActiveRide,
        }),
      );

  /// Alerts the caller may see: their own, or their students', or all (admin).
  Future<List<SosEvent>> myAlerts() async {
    final rows = await _client.getList('/sos/');
    return rows.map(SosEvent.fromJson).toList();
  }

  Future<SosEvent> byId(String id) async =>
      SosEvent.fromJson(await _client.get('/sos/$id/'));

  /// Stand down an alert. The raiser may close their own; admins may close any.
  Future<SosEvent> resolve(String id, {String note = ''}) async =>
      SosEvent.fromJson(
        await _client.post('/sos/$id/resolve/', {'note': note}),
      );
}
