import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/domain/generated.dart';
import '../../shared/feedback.dart';
import '../../shared/formatting.dart';
import 'models/app_notification.dart';
import 'notifications_controller.dart';

/// The notification inbox, for every role.
///
/// Nothing is pushed in this phase — the list is filled by polling, and the
/// footer says so rather than letting the UI imply otherwise.
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<NotificationsController>().refresh();
    });
  }

  Future<void> _refresh() => context.read<NotificationsController>().refresh();

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<NotificationsController>();
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          if (controller.hasUnread)
            TextButton(
              key: const Key('mark-all-read'),
              onPressed:
                  controller.busy ? null : () => controller.markAllRead(),
              child: const Text('Mark all read'),
            ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (controller.error != null) ...[
              ErrorPanel(message: controller.error!, onRetry: _refresh),
              const SizedBox(height: 16),
            ],
            if (controller.items.isEmpty && !controller.busy)
              const Padding(
                padding: EdgeInsets.only(top: 60),
                child: EmptyState(
                  icon: Icons.notifications_none,
                  title: 'Nothing yet',
                  description:
                      'Ride updates and emergency alerts will appear here.',
                ),
              )
            else
              for (final item in controller.items)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: _NotificationCard(
                    notification: item,
                    onTap:
                        item.isRead ? null : () => controller.markRead(item.id),
                  ),
                ),
            if (controller.items.isNotEmpty) ...[
              const SizedBox(height: 16),
              Text(
                'Delivered in-app only. Push notifications are not part of this '
                'prototype phase.',
                textAlign: TextAlign.center,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.outline,
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _NotificationCard extends StatelessWidget {
  const _NotificationCard({required this.notification, this.onTap});

  final AppNotification notification;
  final VoidCallback? onTap;

  /// Emergencies are visually distinct — they are the one kind that must not be
  /// skimmed past.
  (Color background, Color foreground, IconData icon) _appearance(
    ColorScheme scheme,
  ) {
    if (notification.isEmergency) {
      return (
        scheme.errorContainer,
        scheme.onErrorContainer,
        Icons.sos_rounded
      );
    }
    final icon = switch (notification.kind) {
      NotificationKind.rideUpdate => Icons.directions_car_outlined,
      NotificationKind.payment => Icons.receipt_long_outlined,
      NotificationKind.verification => Icons.verified_outlined,
      NotificationKind.announcement => Icons.campaign_outlined,
      NotificationKind.sos => Icons.sos_rounded,
    };
    return (scheme.surfaceContainerHighest, scheme.onSurface, icon);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final (background, foreground, icon) = _appearance(scheme);

    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(14),
      child: Opacity(
        opacity: notification.isRead ? 0.62 : 1,
        child: Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: background,
            borderRadius: BorderRadius.circular(14),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(icon, size: 20, color: foreground),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            notification.title,
                            style: theme.textTheme.titleSmall?.copyWith(
                              color: foreground,
                              fontWeight: notification.isRead
                                  ? FontWeight.w500
                                  : FontWeight.w700,
                            ),
                          ),
                        ),
                        if (!notification.isRead)
                          Container(
                            key: const Key('unread-dot'),
                            width: 8,
                            height: 8,
                            decoration: BoxDecoration(
                              shape: BoxShape.circle,
                              color: scheme.primary,
                            ),
                          ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      notification.body,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: foreground,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      '${notification.kindLabel} · '
                      '${friendlyDateTime(notification.createdAt)}',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: foreground.withValues(alpha: 0.7),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A bell with an unread count, for an app bar.
class NotificationBell extends StatelessWidget {
  const NotificationBell({super.key});

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<NotificationsController>();
    final scheme = Theme.of(context).colorScheme;

    return IconButton(
      key: const Key('notification-bell'),
      tooltip: 'Notifications',
      onPressed: () {
        Navigator.of(context)
            .push(
          MaterialPageRoute(builder: (_) => const NotificationsScreen()),
        )
            .then((_) {
          if (context.mounted) controller.refreshCount();
        });
      },
      icon: Badge(
        isLabelVisible: controller.hasUnread,
        label: Text('${controller.unread}'),
        backgroundColor: scheme.error,
        child: const Icon(Icons.notifications_outlined),
      ),
    );
  }
}
