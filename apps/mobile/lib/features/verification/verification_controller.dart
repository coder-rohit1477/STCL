import '../rides/ride_controllers.dart';
import 'models/driver_profile.dart';
import 'verification_repository.dart';

/// The driver's own view of their verification.
///
/// Every state change comes from a re-read of the backend. The controller never
/// marks a driver verified locally — an administrator's decision is the only
/// thing that moves this, and the app finds out by asking again.
class VerificationController extends LoadingController {
  VerificationController(this._repository);

  final VerificationRepository _repository;

  DriverProfile? _profile;

  DriverProfile? get profile => _profile;
  bool get isVerified => _profile?.isVerified ?? false;
  bool get isAwaitingReview => _profile?.isAwaitingReview ?? false;
  bool get needsSubmission => _profile?.needsSubmission ?? true;

  Future<bool> refresh() => guard(() async {
        _profile = await _repository.myProfile();
      });

  Future<bool> submit({
    required String licenceNumber,
    required String identityNumber,
  }) =>
      guard(() async {
        _profile = await _repository.submitDocuments(
          licenceNumber: licenceNumber,
          identityNumber: identityNumber,
        );
      });

  Future<bool> registerVehicle({
    required String registrationNumber,
    required String make,
    required String model,
    String colour = '',
    int seatCapacity = 4,
  }) =>
      guard(() async {
        await _repository.registerVehicle(
          registrationNumber: registrationNumber,
          make: make,
          model: model,
          colour: colour,
          seatCapacity: seatCapacity,
        );
        // Re-read rather than patch: the RC's state belongs to the backend.
        _profile = await _repository.myProfile();
      });
}
