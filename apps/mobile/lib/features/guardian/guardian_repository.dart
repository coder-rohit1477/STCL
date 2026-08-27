import '../../core/api/api_client.dart';
import '../rides/models/ride.dart';
import '../rides/models/ride_track.dart';
import 'models/guardian_student.dart';

/// Guardian calls, split by who is asking.
///
/// The guardian side is entirely read-only. The student side is how access is
/// granted and revoked — a guardian can never call it.
class GuardianRepository {
  GuardianRepository(this._client);

  final ApiClient _client;

  // ------------------------------------------------- guardian (read-only)

  /// Students who have authorised this guardian.
  Future<List<GuardianStudent>> myStudents() async {
    final rows = await _client.getList('/guardian/students/');
    return rows.map(GuardianStudent.fromJson).toList();
  }

  /// In-flight rides of every student this guardian follows.
  Future<List<Ride>> activeRides() async {
    final rows = await _client.getList('/guardian/rides/active/');
    return rows.map(Ride.fromJson).toList();
  }

  Future<List<Ride>> studentHistory(String studentId) async {
    final rows = await _client.getList('/guardian/students/$studentId/rides/');
    return rows.map(Ride.fromJson).toList();
  }

  /// Live state and driver location for a ride.
  ///
  /// Returns 403 through [ApiException] when the student has turned live
  /// location off, which the UI explains rather than hiding.
  Future<RideTrack> track(String rideId) async =>
      RideTrack.fromJson(await _client.get('/rides/$rideId/track/'));

  // -------------------------------------------------- student (management)

  Future<List<GuardianLink>> myGuardians() async {
    final rows = await _client.getList('/guardians/');
    return rows.map(GuardianLink.fromJson).toList();
  }

  Future<GuardianLink> authorise({
    required String phone,
    String relationship = '',
  }) async =>
      GuardianLink.fromJson(
        await _client.post('/guardians/', {
          'phone': phone,
          'relationship': relationship,
        }),
      );
}
