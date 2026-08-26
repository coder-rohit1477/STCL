import 'package:flutter/foundation.dart';

import '../../core/api/api_client.dart';
import '../../core/domain/generated.dart';

/// Holds the signed-in user and the role that selects the app experience.
///
/// A single Flutter codebase serves Students and Drivers (and read-only
/// Guardians); [role] is what switches the shell, so no UI or business logic is
/// duplicated across separate apps.
class Session extends ChangeNotifier {
  Session({required ApiClient client}) : _client = client;

  final ApiClient _client;

  Role? _role;
  String? _fullName;
  bool _busy = false;
  String? _error;

  Role? get role => _role;
  String? get fullName => _fullName;
  bool get busy => _busy;
  String? get error => _error;
  bool get isSignedIn => _role != null;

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
      _client.setAccessToken(tokens['access'] as String);

      final me = await _client.get('/auth/me/');
      _role = Role.fromWire(me['role'] as String);
      _fullName = me['full_name'] as String?;
    } on ApiException catch (exception) {
      _error = exception.statusCode == 401
          ? 'Incorrect phone number or password.'
          : exception.message;
    } catch (_) {
      _error =
          'Could not reach the STCL backend. Is the Django server running?';
    } finally {
      _busy = false;
      notifyListeners();
    }
  }

  void signOut() {
    _client.setAccessToken(null);
    _role = null;
    _fullName = null;
    _error = null;
    notifyListeners();
  }
}
