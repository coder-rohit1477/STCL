import '../../core/api/api_client.dart';
import 'models/ride_rating.dart';

/// Reading and leaving the caller's own rating of a ride, in either
/// direction. Requests name only the ride; the backend checks the caller
/// took (or drove) it, that it is completed, and resolves who is rated.
class RatingsRepository {
  RatingsRepository(this._client);

  final ApiClient _client;

  /// The caller's own rating for [subject], or null if they have not rated.
  Future<RideRating?> myRating(RatingSubject subject) async {
    final json = await _client.get(subject.path);
    final rating = json['rating'];
    return rating is Map<String, dynamic> ? RideRating.fromJson(rating) : null;
  }

  Future<RideRating> submit(RatingSubject subject, RatingDraft draft) async =>
      RideRating.fromJson(await _client.post(subject.path, draft.toJson()));
}
