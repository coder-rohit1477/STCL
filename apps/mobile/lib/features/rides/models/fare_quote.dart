/// A fixed-fare preview for a trip, shown before the student confirms.
///
/// The SRS mandates fixed pricing, so the same trip always quotes the same
/// fare. [breakdown] carries the components so the price is transparent.
class FareQuote {
  const FareQuote({
    required this.distanceKm,
    required this.fareAmount,
    required this.currency,
    required this.breakdown,
  });

  factory FareQuote.fromJson(Map<String, dynamic> json) => FareQuote(
        distanceKm: json['distance_km'] as String,
        fareAmount: json['fare_amount'] as String,
        currency: json['currency'] as String? ?? 'INR',
        breakdown: (json['breakdown'] as Map<String, dynamic>? ?? {})
            .map((key, value) => MapEntry(key, value.toString())),
      );

  final String distanceKm;
  final String fareAmount;
  final String currency;
  final Map<String, String> breakdown;

  String get baseFare => breakdown['base_fare'] ?? '';
  String get perKmRate => breakdown['per_km_rate'] ?? '';
  String get distanceComponent => breakdown['distance_component'] ?? '';
}
