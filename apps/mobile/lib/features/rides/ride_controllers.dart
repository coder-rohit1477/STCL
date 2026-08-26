import 'package:flutter/foundation.dart';

import '../../core/api/api_client.dart';
import '../../core/domain/generated.dart';
import 'models/driver_availability.dart';
import 'models/fare_quote.dart';
import 'models/place.dart';
import 'models/ride.dart';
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
}

/// Driver-side state: availability, the open request queue, and active rides.
class DriverRidesController extends LoadingController {
  DriverRidesController(this._repository);

  final RidesRepository _repository;

  DriverAvailability? _availability;
  List<Ride> _requests = const [];
  List<Ride> _activeRides = const [];

  DriverAvailability? get availability => _availability;
  List<Ride> get requests => _requests;
  List<Ride> get activeRides => _activeRides;

  bool get isOnline => _availability?.isOnline ?? false;
  bool get isVerified => _availability?.isVerified ?? false;
  bool get canAcceptRides => _availability?.canAcceptRides ?? false;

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
}
