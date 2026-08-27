import '../../../core/domain/generated.dart';

/// One notification in a user's inbox.
///
/// [pushedAt] is always null in this phase — that is the honest signal that no
/// push was sent. Clients see changes by polling.
class AppNotification {
  const AppNotification({
    required this.id,
    required this.kind,
    required this.kindLabel,
    required this.title,
    required this.body,
    required this.isRead,
    required this.createdAt,
    this.rideId,
    this.readAt,
    this.pushedAt,
  });

  factory AppNotification.fromJson(Map<String, dynamic> json) =>
      AppNotification(
        id: json['id'] as String,
        kind: NotificationKind.fromWire(json['kind'] as String),
        kindLabel: json['kind_label'] as String? ?? json['kind'] as String,
        title: json['title'] as String,
        body: json['body'] as String,
        isRead: json['is_read'] as bool? ?? false,
        createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
        rideId: json['ride_id'] as String?,
        readAt: json['read_at'] == null
            ? null
            : DateTime.parse(json['read_at'] as String).toLocal(),
        pushedAt: json['pushed_at'] == null
            ? null
            : DateTime.parse(json['pushed_at'] as String).toLocal(),
      );

  final String id;
  final NotificationKind kind;
  final String kindLabel;
  final String title;
  final String body;
  final bool isRead;
  final DateTime createdAt;
  final String? rideId;
  final DateTime? readAt;
  final DateTime? pushedAt;

  bool get isEmergency => kind == NotificationKind.sos;
}
