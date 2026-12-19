/// The driver's own commute: their cab, the students on it, the morning run,
/// and how they are rated.
///
/// Every type here mirrors one of the four read-only `/driver/...` commute
/// endpoints. Decimals arrive from the API as strings ("4.07") and stay
/// strings until display, so nothing is rounded twice.
library;

/// `GET /driver/dashboard/`: who the driver is, what they drive, how they rate.
class DriverCommuteDashboard {
  const DriverCommuteDashboard({
    required this.fullName,
    required this.verificationState,
    required this.verificationStateLabel,
    required this.isOnline,
    required this.summary,
    this.cab,
  });

  factory DriverCommuteDashboard.fromJson(Map<String, dynamic> json) {
    final driver = json['driver'] as Map<String, dynamic>? ?? const {};
    final cab = json['cab'] as Map<String, dynamic>?;
    return DriverCommuteDashboard(
      fullName: driver['full_name'] as String? ?? '',
      verificationState: driver['verification_state'] as String? ?? '',
      verificationStateLabel:
          driver['verification_state_label'] as String? ?? '',
      isOnline: driver['is_online'] as bool? ?? false,
      cab: cab == null ? null : CommuteCab.fromJson(cab),
      summary: PerformanceSummary.fromJson(
        json['performance'] as Map<String, dynamic>? ?? const {},
      ),
    );
  }

  final String fullName;
  final String verificationState;
  final String verificationStateLabel;
  final bool isOnline;

  /// Null until an administrator assigns this driver a cab. That is a state of
  /// the world, not an error: the API answers 200 with `cab: null`.
  final CommuteCab? cab;
  final PerformanceSummary summary;
}

/// The cab a driver runs, and the pickup area it serves.
class CommuteCab {
  const CommuteCab({
    required this.label,
    required this.registrationNumber,
    required this.make,
    required this.model,
    required this.colour,
    required this.occupiedSeats,
    required this.seatCapacity,
    required this.areaName,
    this.areaDiameterKm,
  });

  factory CommuteCab.fromJson(Map<String, dynamic> json) {
    final cluster = json['cluster'] as Map<String, dynamic>? ?? const {};
    return CommuteCab(
      label: json['label'] as String? ?? '',
      registrationNumber: json['registration_number'] as String? ?? '',
      make: json['make'] as String? ?? '',
      model: json['model'] as String? ?? '',
      colour: json['colour'] as String? ?? '',
      occupiedSeats: json['occupied_seats'] as int? ?? 0,
      seatCapacity: json['seat_capacity'] as int? ?? 0,
      areaName: cluster['name'] as String? ?? '',
      areaDiameterKm: cluster['diameter_km'] as String?,
    );
  }

  final String label;
  final String registrationNumber;
  final String make;
  final String model;
  final String colour;
  final int occupiedSeats;
  final int seatCapacity;
  final String areaName;
  final String? areaDiameterKm;

  /// "Blue Mahindra Marazzo", skipping whatever the record leaves blank.
  String get vehicle =>
      [colour, make, model].where((part) => part.isNotEmpty).join(' ');

  bool get isFull => seatCapacity > 0 && occupiedSeats >= seatCapacity;
}

/// The headline numbers, shared by the dashboard and the ratings screen.
class PerformanceSummary {
  const PerformanceSummary({
    required this.ratingsCount,
    required this.performancePoints,
    required this.completedRides,
    this.averageRating,
  });

  factory PerformanceSummary.fromJson(Map<String, dynamic> json) =>
      PerformanceSummary(
        averageRating: json['average_rating'] as String?,
        ratingsCount: json['ratings_count'] as int? ?? 0,
        performancePoints: json['performance_points'] as int? ?? 0,
        completedRides: json['completed_rides_count'] as int? ?? 0,
      );

  /// Null until somebody rates this driver: unrated is not badly rated.
  final String? averageRating;
  final int ratingsCount;
  final int performancePoints;
  final int completedRides;
}

/// One pickup on the morning run. Built from `/driver/route/`, with the
/// university id joined in from `/driver/roster/` by pickup sequence.
class CommuteStop {
  const CommuteStop({
    required this.sequence,
    required this.fullName,
    required this.pickupAddress,
    required this.legDistanceKm,
    this.universityId = '',
  });

  factory CommuteStop.fromJson(Map<String, dynamic> json) => CommuteStop(
        sequence: json['pickup_sequence'] as int? ?? 0,
        fullName: json['full_name'] as String? ?? '',
        pickupAddress: json['pickup_address'] as String? ?? '',
        legDistanceKm: json['leg_distance_km'] as String? ?? '0',
      );

  final int sequence;
  final String fullName;
  final String pickupAddress;

  /// Distance from the previous stop; "0.00" for the first.
  final String legDistanceKm;
  final String universityId;

  CommuteStop withUniversityId(String id) => CommuteStop(
        sequence: sequence,
        fullName: fullName,
        pickupAddress: pickupAddress,
        legDistanceKm: legDistanceKm,
        universityId: id,
      );
}

/// `GET /driver/route/`: the stops in pickup order and the total distance.
class CommuteRoute {
  const CommuteRoute({required this.stops, this.totalKm});

  factory CommuteRoute.fromJson(Map<String, dynamic> json) => CommuteRoute(
        totalKm: json['total_route_km'] as String?,
        stops: [
          for (final row in json['stops'] as List? ?? const [])
            CommuteStop.fromJson(row as Map<String, dynamic>),
        ]..sort((a, b) => a.sequence.compareTo(b.sequence)),
      );

  /// Null when the driver has no cab.
  final String? totalKm;
  final List<CommuteStop> stops;

  /// The same route with each stop's university id filled from the roster.
  ///
  /// Matched on pickup sequence, which the backend keeps unique per cab. A
  /// stop the roster does not list keeps a blank id rather than a wrong one.
  CommuteRoute withRoster(List<Map<String, dynamic>> roster) {
    final ids = {
      for (final row in roster)
        if (row['pickup_sequence'] is int)
          row['pickup_sequence'] as int: row['university_id'] as String? ?? '',
    };
    return CommuteRoute(
      totalKm: totalKm,
      stops: [
        for (final stop in stops)
          stop.withUniversityId(ids[stop.sequence] ?? ''),
      ],
    );
  }
}

/// `GET /driver/performance/`: the ratings, broken down.
class DriverPerformance {
  const DriverPerformance({
    required this.summary,
    required this.categories,
    required this.distribution,
    required this.comments,
  });

  factory DriverPerformance.fromJson(Map<String, dynamic> json) {
    final categories = json['categories'] as Map<String, dynamic>? ?? const {};
    final distribution =
        json['score_distribution'] as Map<String, dynamic>? ?? const {};
    return DriverPerformance(
      summary: PerformanceSummary.fromJson(json),
      categories: [
        for (final (key, label) in _categoryLabels)
          RatingCategory(label: label, average: categories[key] as String?),
      ],
      distribution: {
        for (var score = 5; score >= 1; score--)
          score: distribution['$score'] as int? ?? 0,
      },
      comments: [
        for (final row in json['recent_comments'] as List? ?? const [])
          RatingComment.fromJson(row as Map<String, dynamic>),
      ],
    );
  }

  static const _categoryLabels = [
    ('punctuality', 'Punctuality'),
    ('behaviour', 'Behaviour'),
    ('safety', 'Safety'),
    ('driving_quality', 'Driving'),
  ];

  final PerformanceSummary summary;
  final List<RatingCategory> categories;

  /// Score (5 down to 1) to how many ratings gave it.
  final Map<int, int> distribution;
  final List<RatingComment> comments;
}

class RatingCategory {
  const RatingCategory({required this.label, this.average});

  final String label;

  /// Null until somebody rates this aspect.
  final String? average;
}

/// Feedback with no author: the API never says which student wrote it.
class RatingComment {
  const RatingComment({
    required this.comment,
    required this.score,
    required this.createdAt,
  });

  factory RatingComment.fromJson(Map<String, dynamic> json) => RatingComment(
        comment: json['comment'] as String? ?? '',
        score: json['score'] as int? ?? 0,
        createdAt: DateTime.tryParse(json['created_at'] as String? ?? '') ??
            DateTime.fromMillisecondsSinceEpoch(0),
      );

  final String comment;
  final int score;
  final DateTime createdAt;
}
