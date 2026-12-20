import '../../core/api/api_client.dart';
import 'models/ride_rating.dart';

/// The student's side of rating a ride. Both calls name only the ride; the
/// backend checks it is the caller's own and completed.
class RatingsRepository {
  RatingsRepository(this._client);

  final ApiClient _client;

  /// The caller's own rating of [rideId], or null if they have not rated it.
  Future<RideRating?> myRating(String rideId) async {
    final json = await _client.get('/rides/$rideId/rating/');
    final rating = json['rating'];
    return rating is Map<String, dynamic> ? RideRating.fromJson(rating) : null;
  }

  Future<RideRating> submit(String rideId, RatingDraft draft) async =>
      RideRating.fromJson(
        await _client.post('/rides/$rideId/rating/', draft.toJson()),
      );
}
