import 'package:flutter/foundation.dart';

import '../../core/api/api_client.dart';
import '../../core/domain/generated.dart';

/// Holds the signed-in user and the role that selects the app experience.
///
/// A single Flutter codebase serves Students and Drivers (and read-only
/// Guardians); [role] is what switches the shell, so no UI or business logic is
/// duplicated across separate apps.
///
/// The sign-in outlives the app: tokens are saved by the [ApiClient], and a
/// launch that finds them asks the backend who they belong to ([restore]) rather
/// than showing the sign-in screen again.
class Session extends ChangeNotifier {
  Session({required ApiClient client}) : _client = client {
    _client.onSessionExpired = _expired;
  }

  final ApiClient _client;

  Role? _role;
  String? _fullName;
  bool _busy = false;
  bool _restoring = false;
  String? _error;
  String? _restoreError;

  Role? get role => _role;
  String? get fullName => _fullName;
  bool get busy => _busy;
  String? get error => _error;
  bool get isSignedIn => _role != null;

  int _epoch = 0;

  /// Changes whenever the signed-in user does: sign-in, restore, sign-out and
  /// expiry. The app rebuilds every controller when it moves, so one user's
  /// rides, cab or payments can never appear on the next user's screens.
  int get epoch => _epoch;

  /// True while a saved sign-in is being checked at launch.
  bool get restoring => _restoring;

  /// Set when a saved sign-in could not be checked because the backend was
  /// unreachable. The tokens are kept: nothing says they are invalid.
  String? get restoreError => _restoreError;

  static const expiredMessage = 'Your session has ended. Please sign in again.';

  /// Resume a sign-in saved by an earlier launch, if the client loaded one.
  ///
  /// Decides synchronously whether there is anything to restore, so a launch
  /// with no saved sign-in goes straight to the sign-in screen without a
  /// loading flash.
  Future<void> restore() async {
    if (!_client.hasSession || isSignedIn) return;
    _restoring = true;
    _restoreError = null;
    notifyListeners();
    try {
      await _loadMe();
    } on NetworkException catch (exception) {
      _restoreError = exception.userMessage;
    } on ApiException catch (exception) {
      // A refused refresh token has already ended the session through
      // [_expired]. Anything else: start again from the sign-in screen.
      if (exception.statusCode != 401) await _client.endSession();
    } finally {
      _restoring = false;
      notifyListeners();
    }
  }

  /// Authenticate against the backend and load the caller's role.
  Future<void> signIn({required String phone, required String password}) async {
    _busy = true;
    _error = null;
    notifyListeners();

    try {
      final tokens = await _client.post('/auth/token/', {
        'phone': phone,
        'password': password,
      });
      await _client.startSession(
        access: tokens['access'] as String,
        refresh: tokens['refresh'] as String,
      );
      await _loadMe();
    } on ApiException catch (exception) {
      await _client.endSession();
      _error = exception.statusCode == 401
          ? 'Incorrect phone number or password.'
          : exception.userMessage;
    } catch (_) {
      await _client.endSession();
      _error =
          'Could not reach the STCL backend. Is the Django server running?';
    } finally {
      _busy = false;
      notifyListeners();
    }
  }

  Future<void> _loadMe() async {
    final me = await _client.get('/auth/me/');
    _role = Role.fromWire(me['role'] as String);
    _fullName = me['full_name'] as String?;
    _epoch++;
  }

  /// Leave on purpose: the saved tokens go too.
  Future<void> signOut() async {
    _epoch++;
    _role = null;
    _fullName = null;
    _error = null;
    _restoreError = null;
    notifyListeners();
    await _client.signOut(); // also revokes the session on the server
  }

  /// The backend refused the refresh token: back to sign-in, saying why.
  void _expired() {
    final wasSignedIn = isSignedIn;
    _epoch++;
    _role = null;
    _fullName = null;
    _restoreError = null;
    // A launch whose saved sign-in had lapsed overnight says so too.
    if (wasSignedIn || _restoring) _error = expiredMessage;
    notifyListeners();
  }
}
