import '../../rides/ride_controllers.dart';
import 'commute_repository.dart';
import 'models/driver_commute.dart';

/// The driver's cab and morning run. Read-only by construction: no method
/// here changes anything on the server.
class DriverCommuteController extends LoadingController {
  DriverCommuteController(this._repository);

  final CommuteRepository _repository;

  DriverCommuteDashboard? _dashboard;
  CommuteRoute? _route;

  DriverCommuteDashboard? get dashboard => _dashboard;
  CommuteRoute? get route => _route;

  /// True once the cab, route and roster have loaded at least once, so a
  /// failed refresh keeps showing the last good data under the error.
  bool get hasCommute => _dashboard != null && _route != null;

  bool get hasCab => _dashboard?.cab != null;

  /// Cab, route and roster together: the route names the stops, the roster
  /// adds each student's university id.
  Future<bool> refresh() => guard(() async {
        final results = await Future.wait<Object>([
          _repository.dashboard(),
          _repository.route(),
          _repository.roster(),
        ]);
        _dashboard = results[0] as DriverCommuteDashboard;
        _route = (results[1] as CommuteRoute)
            .withRoster(results[2] as List<Map<String, dynamic>>);
      });
}

/// The driver's ratings. Its own controller, so a failure on the ratings
/// screen never shows up as an error on the commute screen beneath it.
class DriverPerformanceController extends LoadingController {
  DriverPerformanceController(this._repository);

  final CommuteRepository _repository;

  DriverPerformance? _performance;

  DriverPerformance? get performance => _performance;

  Future<bool> refresh() => guard(() async {
        _performance = await _repository.performance();
      });
}
