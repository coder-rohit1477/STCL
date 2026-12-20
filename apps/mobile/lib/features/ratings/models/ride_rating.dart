/// A student's rating of the driver who completed their ride, as the student
/// who wrote it reads it back. It names neither the rater nor the driver:
/// the driver is implied by the ride.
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
