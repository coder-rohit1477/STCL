import '../../core/api/api_client.dart';
import '../rides/models/ride.dart';
import '../rides/models/ride_track.dart';
import '../rides/ride_controllers.dart';
import 'guardian_repository.dart';
import 'models/guardian_student.dart';

/// Everything a guardian can see. Read-only by construction: this controller
/// exposes no method that mutates a ride.
class GuardianController extends LoadingController {
  GuardianController(this._repository);

  final GuardianRepository _repository;

  List<GuardianStudent> _students = const [];
  List<Ride> _activeRides = const [];
  RideTrack? _track;

  /// Set when the student has turned live location off for this guardian.
  String? _trackDenied;

  List<GuardianStudent> get students => _students;
  List<Ride> get activeRides => _activeRides;
  RideTrack? get track => _track;
  String? get trackDenied => _trackDenied;
  bool get hasStudents => _students.isNotEmpty;

  /// The student a ride belongs to, for labelling a multi-student list.
  GuardianStudent? studentFor(Ride ride) {
    final name = ride.student?.fullName;
    if (name == null) return null;
    return _students.where((s) => s.fullName == name).firstOrNull;
  }

  Future<bool> refresh() => guard(() async {
        final results = await Future.wait([
          _repository.myStudents(),
          _repository.activeRides(),
        ]);
        _students = results[0] as List<GuardianStudent>;
        _activeRides = results[1] as List<Ride>;
      });

  /// Read the live state and location for one ride.
  ///
  /// A 403 here is a permission the student revoked, not a failure — it is
  /// reported separately so the UI can explain it plainly.
  Future<bool> loadTrack(String rideId) async {
    _trackDenied = null;
    final ok = await guard(() async {
      try {
        _track = await _repository.track(rideId);
      } on ApiException catch (error) {
        if (error.statusCode == 403) {
          _track = null;
          _trackDenied = error.userMessage;
          return;
        }
        rethrow;
      }
    });
    return ok;
  }

  /// A snapshot pushed over the live socket.
  void applyTrack(RideTrack track) {
    _track = track;
    _trackDenied = null;
    notifyListeners();
  }

  /// The live socket was refused because the student turned live location
  /// off: the same state a 403 from the poll produces.
  void denyTrack(String message) {
    _track = null;
    _trackDenied = message;
    notifyListeners();
  }

  void clearTrack() {
    _track = null;
    _trackDenied = null;
  }
}

extension _FirstOrNull<T> on Iterable<T> {
  T? get firstOrNull => isEmpty ? null : first;
}
