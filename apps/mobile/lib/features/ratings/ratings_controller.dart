import '../rides/ride_controllers.dart';
import 'models/ride_rating.dart';
import 'ratings_repository.dart';

/// Which rides the caller has rated, and the act of rating one.
class RatingsController extends LoadingController {
  RatingsController(this._repository);

  final RatingsRepository _repository;

  /// Subject path to the caller's rating, or to null once known to be
  /// unrated. A subject absent from the map has not been checked yet.
  final Map<String, RideRating?> _ratings = {};
  bool _submitting = false;

  bool isKnown(RatingSubject subject) => _ratings.containsKey(subject.path);
  RideRating? ratingFor(RatingSubject subject) => _ratings[subject.path];

  /// True while a rating is on its way: the form disables its button, so a
  /// double tap cannot send two.
  bool get submitting => _submitting;

  Future<bool> load(RatingSubject subject) => guard(() async {
        _ratings[subject.path] = await _repository.myRating(subject);
      });

  /// Send [draft] for [subject]. True once the backend has stored it.
  Future<bool> submit(RatingSubject subject, RatingDraft draft) async {
    if (_submitting) return false;
    _submitting = true;
    try {
      return await guard(() async {
        _ratings[subject.path] = await _repository.submit(subject, draft);
      });
    } finally {
      _submitting = false;
      notifyListeners();
    }
  }
}
