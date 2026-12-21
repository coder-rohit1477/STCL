import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../core/api/api_client.dart';
import '../../core/domain/generated.dart';
import 'live_track.dart';
import 'models/driver_availability.dart';
import 'models/fare_quote.dart';
import 'models/place.dart';
import 'models/ride.dart';
import 'models/ride_track.dart';
import 'rides_repository.dart';

/// Turns any thrown error into a message safe to show a user.
String messageFor(Object error) => switch (error) {
      ApiException() => error.userMessage,
      NetworkException() => error.userMessage,
      _ => 'Something went wrong. Please try again.',
    };

/// Shared loading/error bookkeeping for the controllers below.
abstract class LoadingController extends ChangeNotifier {
  bool _busy = false;
  String? _error;

  bool get busy => _busy;
  String? get error => _error;

  void clearError() {
    if (_error == null) return;
    _error = null;
    notifyListeners();
  }

  /// Run [action], reporting failures as a user-facing message.
  ///
  /// Returns true when the action succeeded.
  Future<bool> guard(Future<void> Function() action) async {
    _busy = true;
    _error = null;
    notifyListeners();
    try {
      await action();
      return true;
    } catch (error) {
      _error = messageFor(error);
      return false;
    } finally {
      _busy = false;
      notifyListeners();
    }
  }
}

/// Student-side ride state: active ride, history, and the booking draft.
class StudentRidesController extends LoadingController {
  StudentRidesController(this._repository);

  final RidesRepository _repository;

  Ride? _activeRide;
  List<Ride> _history = const [];

  Ride? get activeRide => _activeRide;
  List<Ride> get history => _history;
  bool get hasActiveRide => _activeRide != null;

  Future<bool> refresh() => guard(() async {
        final results = await Future.wait([
          _repository.myActiveRide(),
          _repository.myRides(),
        ]);
        _activeRide = results[0] as Ride?;
        _history = results[1] as List<Ride>;
      });

  /// Re-read the active ride from the backend.
  ///
  /// This is how the student sees a driver's acceptance: the state lives in the
  /// database, and the app asks for it again. Nothing is simulated locally.
  Future<bool> refreshActiveRide() => guard(() async {
        _activeRide = await _repository.myActiveRide();
      });

  Future<FareQuote?> quote({
    required Place pickup,
    required Place destination,
  }) async {
    FareQuote? result;
    await guard(() async {
      result =
          await _repository.quote(pickup: pickup, destination: destination);
    });
    return result;
  }

  Future<Ride?> book({
    required Place pickup,
    required Place destination,
    required RideType rideType,
    DateTime? scheduledFor,
  }) async {
    Ride? created;
    final ok = await guard(() async {
      created = await _repository.createRide(
        pickup: pickup,
        destination: destination,
        rideType: rideType,
        scheduledFor: scheduledFor,
      );
    });
    if (!ok) return null;
    _activeRide = created;
    _history = [created!, ..._history];
    notifyListeners();
    return created;
  }

  /// Cancel the active ride. The backend decides whether it is allowed.
  Future<bool> cancel({String reason = ''}) async {
    final ride = _activeRide;
    if (ride == null) return false;

    final ok = await guard(() async {
      final cancelled = await _repository.cancelRide(ride.id, reason: reason);
      _activeRide = cancelled;
      _history = [
        for (final entry in _history)
          if (entry.id == cancelled.id) cancelled else entry,
      ];
    });
    return ok;
  }
}

/// Driver-side state: availability, the open request queue, and active rides.
class DriverRidesController extends LoadingController {
  DriverRidesController(this._repository);

  final RidesRepository _repository;

  DriverAvailability? _availability;
  List<Ride> _requests = const [];
  List<Ride> _activeRides = const [];
  List<Ride>? _tripHistory;

  DriverAvailability? get availability => _availability;
  List<Ride> get requests => _requests;
  List<Ride> get activeRides => _activeRides;

  /// Past trips, once loaded; null until the history screen first asks.
  List<Ride>? get tripHistory => _tripHistory;

  bool get isOnline => _availability?.isOnline ?? false;
  bool get isVerified => _availability?.isVerified ?? false;
  bool get canAcceptRides => _availability?.canAcceptRides ?? false;

  /// Load the driver's finished trips. Fetched on demand, not with
  /// [refresh]: the home screen polls, and history does not need to.
  Future<bool> loadTripHistory() => guard(() async {
        _tripHistory = await _repository.myTripHistory();
      });

  Future<bool> refresh() => guard(() async {
        _availability = await _repository.availability();
        _activeRides = await _repository.myActiveRides();
        // An offline or unverified driver has no queue to show.
        _requests = _availability!.canAcceptRides
            ? await _repository.availableRequests()
            : const [];
      });

  Future<bool> setOnline({required bool online}) async {
    final ok = await guard(() async {
      _availability = await _repository.setAvailability(online: online);
      _requests = _availability!.canAcceptRides
          ? await _repository.availableRequests()
          : const [];
    });
    return ok;
  }

  /// Accept a request, then re-read both lists from the backend.
  Future<Ride?> accept(String rideId) async {
    Ride? accepted;
    final ok = await guard(() async {
      accepted = await _repository.acceptRide(rideId);
      _activeRides = await _repository.myActiveRides();
      _requests = await _repository.availableRequests();
    });
    return ok ? accepted : null;
  }

  // ----------------------------------------------------- ride lifecycle
  //
  // Each action calls the backend and returns the ride the backend produced.
  // The screen renders that, so what is on the driver's phone is always what is
  // in the database — no optimistic state changes.

  Future<Ride?> _act(
    String rideId,
    Future<Ride> Function(String id) action,
  ) async {
    Ride? updated;
    final ok = await guard(() async {
      updated = await action(rideId);
      _activeRides = await _repository.myActiveRides();
    });
    return ok ? updated : null;
  }

  Future<Ride?> markArriving(String rideId) =>
      _act(rideId, _repository.markArriving);

  Future<Ride?> markArrived(String rideId) =>
      _act(rideId, _repository.markArrived);

  Future<Ride?> startTrip(String rideId) => _act(rideId, _repository.startTrip);

  Future<Ride?> completeTrip(String rideId) =>
      _act(rideId, _repository.completeTrip);

  Future<Ride?> cancelRide(String rideId, {String reason = ''}) => _act(
        rideId,
        (id) => _repository.cancelRide(id, reason: reason),
      );

  // ---------------------------------------------------- simulated feed

  LocationPing? _lastPing;

  /// The most recent point this driver's device pushed, for display.
  LocationPing? get lastPing => _lastPing;

  /// Advance the server-side simulated location by one step.
  Future<LocationPing?> simulateLocation(String rideId) async {
    LocationPing? ping;
    final ok = await guard(() async {
      ping = await _repository.simulateLocation(rideId);
      _lastPing = ping;
    });
    return ok ? ping : null;
  }
}

/// Follows one ride's live tracking feed: pushed over a socket when it can
/// be, polled when it cannot (see [TrackingScheduler]).
///
/// The driver's position and the ride's state come from the server: the
/// socket pushes the same snapshot as `GET /rides/<id>/track/`. This class
/// never advances a ride or moves a marker on its own.
class RideTrackingController extends LoadingController {
  RideTrackingController(
    this._repository, {
    Duration interval = const Duration(seconds: 4),
    Duration safetyInterval = const Duration(seconds: 30),
    LiveTrackSource? live,
  }) {
    _scheduler = TrackingScheduler(
      poll: _fetch,
      onTrack: (track) {
        _track = track;
        // A push proves the feed works: drop a stale poll error.
        clearError();
        notifyListeners();
      },
      onChange: notifyListeners,
      live: live,
      fastInterval: interval,
      safetyInterval: safetyInterval,
    );
  }

  final RidesRepository _repository;
  late final TrackingScheduler _scheduler;
  RideTrack? _track;
  bool _disposed = false;

  RideTrack? get track => _track;
  TrackingMode get mode => _scheduler.mode;

  /// True while following the ride, by either route.
  bool get isPolling => _scheduler.mode != TrackingMode.stopped;

  /// True while the server pushes changes over the socket.
  bool get isLive => _scheduler.mode == TrackingMode.live;

  /// When the latest snapshot arrived, pushed or polled.
  DateTime? get lastPolledAt => _scheduler.lastUpdatedAt;

  /// Begin following [rideId]. Safe to call again with the same id.
  void start(String rideId) {
    if (_scheduler.rideId != rideId) _track = null;
    _scheduler.start(rideId);
  }

  void stop() => _scheduler.stop();

  /// Fetch once. Exposed so a pull-to-refresh, and a test, can be explicit.
  Future<bool> pollOnce() async => await _scheduler.pollNow() != null;

  Future<RideTrack?> _fetch(String rideId) async {
    RideTrack? fetched;
    final ok = await guard(() async {
      fetched = await _repository.track(rideId);
    });
    if (ok && rideId == _scheduler.rideId) _track = fetched;
    return ok ? fetched : null;
  }

  @override
  void dispose() {
    _disposed = true;
    _scheduler.dispose();
    super.dispose();
  }

  @override
  void notifyListeners() {
    // A poll or a push can land after the screen is gone.
    if (_disposed) return;
    super.notifyListeners();
  }
}
