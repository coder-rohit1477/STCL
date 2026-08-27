import '../core/domain/generated.dart';

/// Display helpers shared by the student and driver screens.

/// Format an amount string from the API as a rupee value.
String rupees(String? amount) {
  if (amount == null || amount.isEmpty) return '—';
  // Trim a trailing ".00" so fares read as "₹259" rather than "₹259.00".
  final trimmed =
      amount.endsWith('.00') ? amount.substring(0, amount.length - 3) : amount;
  return '₹$trimmed';
}

const List<String> _months = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

String _two(int value) => value.toString().padLeft(2, '0');

/// "12:05" in 24-hour form.
String clockTime(DateTime when) => '${_two(when.hour)}:${_two(when.minute)}';

/// "26 Aug" — a date with no time, for periods and schedules.
String friendlyDate(DateTime when) => '${when.day} ${_months[when.month - 1]}';

/// "26 Aug, 12:05", or "Today, 12:05" when it falls on [relativeTo].
String friendlyDateTime(DateTime when, {DateTime? relativeTo}) {
  final now = relativeTo ?? DateTime.now();
  final sameDay =
      when.year == now.year && when.month == now.month && when.day == now.day;
  if (sameDay) return 'Today, ${clockTime(when)}';

  final tomorrow = now.add(const Duration(days: 1));
  final isTomorrow = when.year == tomorrow.year &&
      when.month == tomorrow.month &&
      when.day == tomorrow.day;
  if (isTomorrow) return 'Tomorrow, ${clockTime(when)}';

  return '${when.day} ${_months[when.month - 1]}, ${clockTime(when)}';
}

/// A short progress hint for each ride state, for the status banner.
String rideStateHint(RideState state) => switch (state) {
      RideState.requested => 'Looking for a nearby driver…',
      RideState.accepted => 'Your driver is assigned.',
      RideState.driverArriving => 'Your driver is on the way.',
      RideState.inProgress => 'You are on your way.',
      RideState.completed => 'This ride is complete.',
      RideState.cancelled => 'This ride was cancelled.',
    };
