import '../../../core/api/api_client.dart';
import 'models/driver_commute.dart';

/// The driver's commute calls. All four are `GET`, and none takes an id: each
/// is a view of the signed-in driver, so there is nothing here to tamper with.
class CommuteRepository {
  CommuteRepository(this._client);

  final ApiClient _client;

  Future<DriverCommuteDashboard> dashboard() async =>
      DriverCommuteDashboard.fromJson(await _client.get('/driver/dashboard/'));

  Future<CommuteRoute> route() async =>
      CommuteRoute.fromJson(await _client.get('/driver/route/'));

  Future<List<Map<String, dynamic>>> roster() =>
      _client.getList('/driver/roster/');

  Future<DriverPerformance> performance() async =>
      DriverPerformance.fromJson(await _client.get('/driver/performance/'));
}
