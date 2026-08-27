import '../../core/api/api_client.dart';
import 'models/app_notification.dart';

/// Notification inbox calls. Every role has an inbox.
class NotificationsRepository {
  NotificationsRepository(this._client);

  final ApiClient _client;

  Future<List<AppNotification>> inbox({bool unreadOnly = false}) async {
    final path = unreadOnly ? '/notifications/?unread=true' : '/notifications/';
    final rows = await _client.getList(path);
    return rows.map(AppNotification.fromJson).toList();
  }

  Future<int> unreadCount() async {
    final json = await _client.get('/notifications/unread-count/');
    return json['unread'] as int? ?? 0;
  }

  Future<AppNotification> markRead(String id) async => AppNotification.fromJson(
        await _client.post('/notifications/$id/read/'),
      );

  Future<int> markAllRead() async {
    final json = await _client.post('/notifications/read-all/');
    return json['marked'] as int? ?? 0;
  }

  /// Register this device for *future* push.
  ///
  /// Firebase Cloud Messaging is not integrated: the token is stored so that
  /// phase has somewhere to read from, and nothing is pushed today.
  Future<void> registerDevice({
    required String token,
    String platform = 'android',
  }) async {
    await _client.post('/notifications/devices/', {
      'token': token,
      'platform': platform,
    });
  }
}
