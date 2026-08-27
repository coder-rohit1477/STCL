import '../rides/ride_controllers.dart';
import 'models/sos.dart';
import 'safety_repository.dart';

/// Emergency state for the student.
///
/// Raising an SOS is a backend call: this controller holds no notion of "an
/// alert is in progress" beyond what the server returned.
class SosController extends LoadingController {
  SosController(this._repository);

  final SafetyRepository _repository;

  List<SosEvent> _alerts = const [];
  SosEvent? _lastRaised;

  List<SosEvent> get alerts => _alerts;

  /// The alert this device most recently raised, for the confirmation screen.
  SosEvent? get lastRaised => _lastRaised;

  /// The caller's still-open alert, if any.
  SosEvent? get openAlert => _alerts.where((alert) => alert.isOpen).firstOrNull;

  Future<bool> refresh() => guard(() async {
        _alerts = await _repository.myAlerts();
      });

  /// Trigger the SOS button.
  ///
  /// [latitude]/[longitude] come from the ride's last known position in this
  /// phase — there is no device GPS. Returns the persisted event, or null.
  Future<SosEvent?> raise({
    required String latitude,
    required String longitude,
    String note = '',
  }) async {
    SosEvent? event;
    final ok = await guard(() async {
      event = await _repository.raise(
        latitude: latitude,
        longitude: longitude,
        note: note,
      );
      _alerts = [event!, ..._alerts];
    });
    if (!ok) return null;
    _lastRaised = event;
    notifyListeners();
    return event;
  }

  /// Stand down an alert the caller raised.
  Future<bool> resolve(String id, {String note = ''}) => guard(() async {
        final resolved = await _repository.resolve(id, note: note);
        _alerts = [
          for (final alert in _alerts)
            if (alert.id == resolved.id) resolved else alert,
        ];
        if (_lastRaised?.id == resolved.id) _lastRaised = resolved;
      });
}

extension _FirstOrNull<T> on Iterable<T> {
  T? get firstOrNull => isEmpty ? null : first;
}
