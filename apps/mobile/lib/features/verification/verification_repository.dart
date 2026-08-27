import '../../core/api/api_client.dart';
import 'models/driver_profile.dart';

/// Driver verification calls.
///
/// Note what is absent: nothing here can set a verification state. A driver
/// submits documents and reads the outcome; only an administrator, through the
/// web panel, decides it.
class VerificationRepository {
  VerificationRepository(this._client);

  final ApiClient _client;

  /// The calling driver's verification status.
  Future<DriverProfile> myProfile() async =>
      DriverProfile.fromJson(await _client.get('/driver/profile/'));

  /// Submit document details for administrator review.
  ///
  /// Reference numbers only: attaching a photograph needs a file-picker plugin,
  /// which this phase does not add. The endpoint accepts multipart uploads, and
  /// the admin panel shows exactly which slots have a scan and which do not —
  /// so nothing here overstates what was handed in.
  Future<DriverProfile> submitDocuments({
    String? licenceNumber,
    String? identityNumber,
  }) async =>
      DriverProfile.fromJson(await _client.post('/driver/documents/', {
        if (licenceNumber != null && licenceNumber.isNotEmpty)
          'licence_number': licenceNumber,
        if (identityNumber != null) 'identity_number': identityNumber,
      }));

  /// Register or update the driver's vehicle. Created PENDING — see the backend.
  Future<DriverVehicle> registerVehicle({
    required String registrationNumber,
    required String make,
    required String model,
    String colour = '',
    int seatCapacity = 4,
  }) async =>
      DriverVehicle.fromJson(await _client.post('/driver/vehicle/', {
        'registration_number': registrationNumber,
        'make': make,
        'model': model,
        'colour': colour,
        'seat_capacity': seatCapacity,
      }));
}
