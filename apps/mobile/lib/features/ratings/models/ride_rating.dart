import '../../rides/models/ride.dart';

/// A rating of one ride, as the person who wrote it reads it back: a
/// student's of their driver, or a driver's of their student. It names
/// neither rater nor subject: the subject is implied by the ride.
class RideRating {
  const RideRating({
    required this.id,
    required this.score,
    required this.comment,
    required this.createdAt,
    this.punctuality,
    this.behaviour,
    this.safety,
    this.drivingQuality,
  });

  factory RideRating.fromJson(Map<String, dynamic> json) => RideRating(
        id: json['id'] as String,
        score: json['score'] as int,
        punctuality: json['punctuality'] as int?,
        behaviour: json['behaviour'] as int?,
        safety: json['safety'] as int?,
        drivingQuality: json['driving_quality'] as int?,
        comment: json['comment'] as String? ?? '',
        createdAt: DateTime.tryParse(json['created_at'] as String? ?? '') ??
            DateTime.fromMillisecondsSinceEpoch(0),
      );

  final String id;
  final int score;

  /// Null when the student left that aspect unrated: not the same as a low
  /// score, and never sent or shown as one.
  final int? punctuality;
  final int? behaviour;
  final int? safety;
  final int? drivingQuality;
  final String comment;
  final DateTime createdAt;
}

/// What the student is about to send. Carries no driver: the backend resolves
/// who is rated from the ride, so a client cannot aim a rating elsewhere.
class RatingDraft {
  const RatingDraft({
    required this.score,
    this.punctuality,
    this.behaviour,
    this.safety,
    this.drivingQuality,
    this.comment = '',
  });

  /// Upper bound the backend enforces on a comment.
  static const maxCommentLength = 2000;

  final int score;
  final int? punctuality;
  final int? behaviour;
  final int? safety;
  final int? drivingQuality;
  final String comment;

  /// Unrated aspects are left out entirely rather than sent as null or 0.
  Map<String, dynamic> toJson() => {
        'score': score,
        if (punctuality != null) 'punctuality': punctuality,
        if (behaviour != null) 'behaviour': behaviour,
        if (safety != null) 'safety': safety,
        if (drivingQuality != null) 'driving_quality': drivingQuality,
        if (comment.trim().isNotEmpty) 'comment': comment.trim(),
      };
}

/// One aspect a rating can be broken down by: the API field and its label.
typedef RatingAspect = ({String field, String label});

/// Who is being rated on which ride, and everything the form says about it.
///
/// Rating goes both ways: a student rates the driver who carried them, and a
/// driver rates the student. The two differ in endpoint, aspects (a passenger
/// is not judged on safety or driving) and who gets to see the result.
class RatingSubject {
  /// The driver of [ride], rated by the student who took it.
  RatingSubject.driverOf(Ride ride)
      : rideId = ride.id,
        name = ride.driver?.fullName ?? 'your driver',
        route = '${ride.pickupAddress} to ${ride.dropoffAddress}',
        path = '/rides/${ride.id}/rating/',
        title = 'Rate your driver',
        aspects = const [
          (field: 'punctuality', label: 'Punctuality'),
          (field: 'behaviour', label: 'Behaviour'),
          (field: 'safety', label: 'Safety'),
          (field: 'driving_quality', label: 'Driving'),
        ],
        inviteText = 'Your score and comment help other students';

  /// The student on [ride], rated by the driver who carried them.
  RatingSubject.studentOf(Ride ride)
      : rideId = ride.id,
        name = ride.student?.fullName ?? 'your passenger',
        route = '${ride.pickupAddress} to ${ride.dropoffAddress}',
        path = '/driver/rides/${ride.id}/rating/',
        title = 'Rate your passenger',
        aspects = const [
          (field: 'punctuality', label: 'On time'),
          (field: 'behaviour', label: 'Behaviour'),
        ],
        inviteText = 'Only the transport office sees it';

  final String rideId;
  final String name;
  final String route;

  /// The endpoint for the caller's own rating of this ride. Also the key the
  /// controller remembers it under, so the two directions never collide.
  final String path;
  final String title;
  final List<RatingAspect> aspects;
  final String inviteText;

  bool get isDriver => path.startsWith('/rides/');
  String get firstName => name.split(' ').first;

  /// What the rater is told about who will read it.
  String get privacyNote => isDriver
      ? '$name will see your score and comment, but not your name.'
      : '$firstName will not see this. The transport office sees how '
          'students are rated.';
}
