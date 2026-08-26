import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/domain/generated.dart';
import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import '../rides/models/fare_quote.dart';
import '../rides/models/place.dart';
import '../rides/ride_controllers.dart';
import 'ride_confirmation_screen.dart';

/// Book Now / Schedule Ride.
///
/// Two taps to a booking in the common case: pick a destination and press Book
/// Now. The scheduling controls only appear once Schedule is chosen, keeping the
/// default path short (the SRS asks for minimal steps).
class BookRideScreen extends StatefulWidget {
  const BookRideScreen({super.key});

  @override
  State<BookRideScreen> createState() => _BookRideScreenState();
}

class _BookRideScreenState extends State<BookRideScreen> {
  Place? _pickup = knownPlaces.first;
  Place? _destination;
  RideType _rideType = RideType.now;
  DateTime? _date;
  TimeOfDay? _time;

  FareQuote? _quote;
  bool _quoting = false;
  String? _validationError;

  bool get _isScheduled => _rideType == RideType.scheduled;

  /// The combined pickup instant for a scheduled ride, if both parts are set.
  DateTime? get _scheduledFor {
    if (!_isScheduled || _date == null || _time == null) return null;
    return DateTime(
      _date!.year,
      _date!.month,
      _date!.day,
      _time!.hour,
      _time!.minute,
    );
  }

  Future<void> _refreshQuote() async {
    final pickup = _pickup;
    final destination = _destination;
    if (pickup == null || destination == null || pickup == destination) {
      setState(() => _quote = null);
      return;
    }
    setState(() => _quoting = true);
    final quote = await context
        .read<StudentRidesController>()
        .quote(pickup: pickup, destination: destination);
    if (!mounted) return;
    setState(() {
      _quote = quote;
      _quoting = false;
    });
  }

  /// Client-side checks, so the student gets feedback without a round trip.
  /// The backend validates the same rules again — it is the authority.
  String? _validate() {
    if (_pickup == null) return 'Choose a pickup point.';
    if (_destination == null) return 'Choose a destination.';
    if (_pickup == _destination) {
      return 'Pickup and destination cannot be the same place.';
    }
    if (_isScheduled) {
      if (_date == null) return 'Choose a date for your scheduled ride.';
      if (_time == null) return 'Choose a pickup time.';
      if (!_scheduledFor!.isAfter(DateTime.now())) {
        return 'Pickup time must be in the future.';
      }
    }
    return null;
  }

  Future<void> _submit() async {
    final problem = _validate();
    setState(() => _validationError = problem);
    if (problem != null) return;

    final controller = context.read<StudentRidesController>();
    final ride = await controller.book(
      pickup: _pickup!,
      destination: _destination!,
      rideType: _rideType,
      scheduledFor: _scheduledFor,
    );
    if (!mounted) return;

    // The failure is already shown by the ErrorPanel above the action button,
    // so there is no snackbar here — one message, one place.
    if (ride == null) return;
    await Navigator.of(context).push(
      MaterialPageRoute(builder: (_) => RideConfirmationScreen(ride: ride)),
    );
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: _date ?? now,
      firstDate: now,
      lastDate: now.add(const Duration(days: 60)),
    );
    if (picked != null) setState(() => _date = picked);
  }

  Future<void> _pickTime() async {
    final picked = await showTimePicker(
      context: context,
      initialTime: _time ?? TimeOfDay.now(),
    );
    if (picked != null) setState(() => _time = picked);
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<StudentRidesController>();
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: const Text('Book a ride')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 120),
        children: [
          const _SectionLabel('Where to?'),
          _PlaceField(
            key: const Key('pickup-field'),
            label: 'Pickup',
            icon: Icons.trip_origin,
            value: _pickup,
            onChanged: (place) {
              setState(() => _pickup = place);
              _refreshQuote();
            },
          ),
          const SizedBox(height: 10),
          _PlaceField(
            key: const Key('destination-field'),
            label: 'Destination',
            icon: Icons.place_outlined,
            value: _destination,
            onChanged: (place) {
              setState(() => _destination = place);
              _refreshQuote();
            },
          ),
          const SizedBox(height: 24),
          const _SectionLabel('When?'),
          SegmentedButton<RideType>(
            key: const Key('ride-type-selector'),
            segments: const [
              ButtonSegment(
                value: RideType.now,
                label: Text('Book now'),
                icon: Icon(Icons.bolt),
              ),
              ButtonSegment(
                value: RideType.scheduled,
                label: Text('Schedule'),
                icon: Icon(Icons.event),
              ),
            ],
            selected: {_rideType},
            onSelectionChanged: (selection) => setState(() {
              _rideType = selection.first;
              _validationError = null;
            }),
          ),
          if (_isScheduled) ...[
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: _PickerTile(
                    key: const Key('date-picker'),
                    icon: Icons.calendar_today_outlined,
                    label: 'Date',
                    value: _date == null
                        ? 'Choose'
                        : '${_date!.day}/${_date!.month}/${_date!.year}',
                    onTap: _pickDate,
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _PickerTile(
                    key: const Key('time-picker'),
                    icon: Icons.schedule,
                    label: 'Pickup time',
                    value: _time == null ? 'Choose' : _time!.format(context),
                    onTap: _pickTime,
                  ),
                ),
              ],
            ),
          ],
          const SizedBox(height: 24),
          _FareCard(quote: _quote, loading: _quoting),
          const SizedBox(height: 8),
          Text(
            'Fixed fare — no surge pricing. Payment is not collected in this '
            'prototype.',
            style: theme.textTheme.bodySmall
                ?.copyWith(color: theme.colorScheme.outline),
          ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              // Errors sit with the action that caused them, not scrolled away
              // above the fold.
              if (_problem(controller) != null) ...[
                ErrorPanel(
                  key: const Key('validation-error'),
                  message: _problem(controller)!,
                ),
                const SizedBox(height: 10),
              ],
              FilledButton.icon(
                key: const Key('confirm-booking-button'),
                onPressed: controller.busy ? null : _submit,
                icon: Icon(_isScheduled ? Icons.event_available : Icons.bolt),
                style: FilledButton.styleFrom(
                  minimumSize: const Size.fromHeight(52),
                ),
                label: Text(
                  controller.busy
                      ? 'Booking…'
                      : _isScheduled
                          ? 'Schedule ride'
                          : 'Book now',
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// The message to show above the action button: a local validation problem
  /// takes precedence over a stale backend error.
  String? _problem(StudentRidesController controller) =>
      _validationError ?? controller.error;
}

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Text(
        text,
        style: Theme.of(context).textTheme.titleSmall?.copyWith(
              color: Theme.of(context).colorScheme.outline,
              letterSpacing: 0.4,
            ),
      ),
    );
  }
}

class _PlaceField extends StatelessWidget {
  const _PlaceField({
    required this.label,
    required this.icon,
    required this.value,
    required this.onChanged,
    super.key,
  });

  final String label;
  final IconData icon;
  final Place? value;
  final ValueChanged<Place?> onChanged;

  @override
  Widget build(BuildContext context) {
    return DropdownButtonFormField<Place>(
      initialValue: value,
      isExpanded: true,
      decoration: InputDecoration(
        labelText: label,
        prefixIcon: Icon(icon),
        border: const OutlineInputBorder(),
      ),
      hint: const Text('Select a location'),
      items: [
        for (final place in knownPlaces)
          DropdownMenuItem(value: place, child: Text(place.label)),
      ],
      onChanged: onChanged,
    );
  }
}

class _PickerTile extends StatelessWidget {
  const _PickerTile({
    required this.icon,
    required this.label,
    required this.value,
    required this.onTap,
    super.key,
  });

  final IconData icon;
  final String label;
  final String value;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(8),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 14),
        decoration: BoxDecoration(
          border: Border.all(color: theme.colorScheme.outlineVariant),
          borderRadius: BorderRadius.circular(8),
        ),
        child: Row(
          children: [
            Icon(icon, size: 18, color: theme.colorScheme.outline),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(label, style: theme.textTheme.labelSmall),
                  Text(value, style: theme.textTheme.bodyMedium),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The fare preview. Empty until both ends of the trip are chosen.
class _FareCard extends StatelessWidget {
  const _FareCard({required this.quote, required this.loading});

  final FareQuote? quote;
  final bool loading;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(14),
      ),
      child: loading
          ? const Row(
              children: [
                SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
                SizedBox(width: 12),
                Text('Calculating fare…'),
              ],
            )
          : quote == null
              ? Row(
                  children: [
                    Icon(Icons.receipt_long_outlined, color: scheme.outline),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Text(
                        'Choose a pickup and destination to see the fare.',
                        style: theme.textTheme.bodyMedium
                            ?.copyWith(color: scheme.outline),
                      ),
                    ),
                  ],
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text('Estimated fare',
                            style: theme.textTheme.titleSmall),
                        Text(
                          rupees(quote!.fareAmount),
                          key: const Key('fare-amount'),
                          style: theme.textTheme.headlineSmall?.copyWith(
                            fontWeight: FontWeight.w700,
                            color: scheme.primary,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      '${quote!.distanceKm} km  ·  base ${rupees(quote!.baseFare)} '
                      '+ ${rupees(quote!.perKmRate)}/km',
                      style: theme.textTheme.bodySmall
                          ?.copyWith(color: scheme.outline),
                    ),
                  ],
                ),
    );
  }
}
