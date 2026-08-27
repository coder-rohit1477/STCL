import '../rides/ride_controllers.dart';
import 'models/app_notification.dart';
import 'notifications_repository.dart';

/// The notification inbox.
///
/// Polling is the delivery mechanism in this phase — nothing is pushed, and the
/// UI says so.
class NotificationsController extends LoadingController {
  NotificationsController(this._repository);

  final NotificationsRepository _repository;

  List<AppNotification> _items = const [];
  int _unread = 0;

  List<AppNotification> get items => _items;
  int get unread => _unread;
  bool get hasUnread => _unread > 0;

  /// Emergency notifications, surfaced separately because they matter most.
  List<AppNotification> get emergencies =>
      _items.where((item) => item.isEmergency).toList();

  Future<bool> refresh() => guard(() async {
        final results = await Future.wait([
          _repository.inbox(),
          _repository.unreadCount(),
        ]);
        _items = results[0] as List<AppNotification>;
        _unread = results[1] as int;
      });

  /// Fetch only the badge count — cheap enough to call on screen focus.
  Future<bool> refreshCount() => guard(() async {
        _unread = await _repository.unreadCount();
      });

  Future<bool> markRead(String id) => guard(() async {
        final updated = await _repository.markRead(id);
        _items = [
          for (final item in _items)
            if (item.id == updated.id) updated else item,
        ];
        _unread = await _repository.unreadCount();
      });

  Future<bool> markAllRead() => guard(() async {
        await _repository.markAllRead();
        _items = await _repository.inbox();
        _unread = 0;
      });
}
