import '../rides/ride_controllers.dart';
import 'models/ride_rating.dart';
import 'ratings_repository.dart';

/// Which rides the student has rated, and the act of rating one.
class RatingsController extends LoadingController {
  RatingsController(this._repository);

  final RatingsRepository _repository;

  /// Ride id to the student's rating, or to null once known to be unrated.
  /// A ride absent from the map has not been checked yet.
  final Map<String, RideRating?> _ratings = {};
  bool _submitting = false;

  bool isKnown(String rideId) => _ratings.containsKey(rideId);
  RideRating? ratingFor(String rideId) => _ratings[rideId];

  /// True while a rating is on its way: the form disables its button, so a
  /// double tap cannot send two.
  bool get submitting => _submitting;

  Future<bool> load(String rideId) => guard(() async {
        _ratings[rideId] = await _repository.myRating(rideId);
      });

  /// Send [draft] for [rideId]. True once the backend has stored it.
  Future<bool> submit(String rideId, RatingDraft draft) async {
    if (_submitting) return false;
    _submitting = true;
    try {
      return await guard(() async {
        _ratings[rideId] = await _repository.submit(rideId, draft);
      });
    } finally {
      _submitting = false;
      notifyListeners();
    }
  }
}
