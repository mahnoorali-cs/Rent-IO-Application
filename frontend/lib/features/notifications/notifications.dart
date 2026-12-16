import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/theme.dart';
import '../../core/security/validators.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/common.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';

class Notifications extends AsyncNotifier<List<AppNotification>> {
  @override
  Future<List<AppNotification>> build() => ref.read(notificationRepositoryProvider).list();

  Future<void> markRead(AppNotification n) async {
    if (n.read) return;
    state = AsyncData([
      for (final x in state.valueOrNull ?? const <AppNotification>[])
        x.id == n.id ? AppNotification(id: x.id, kind: x.kind, title: x.title, body: x.body, targetId: x.targetId, createdAt: x.createdAt, read: true) : x,
    ]);
    try {
      await ref.read(notificationRepositoryProvider).markRead(n.id);
    } catch (_) {/* not critical */}
  }
}

final notificationsProvider = AsyncNotifierProvider<Notifications, List<AppNotification>>(Notifications.new);

final unreadCountProvider = Provider<int>((ref) => ref.watch(notificationsProvider).valueOrNull?.where((n) => !n.read).length ?? 0);

/// Builds an in-app route for a notification. Only known kinds and safe ids
/// produce a route, so a crafted push payload cannot open arbitrary screens.
String? routeFor(AppNotification n) {
  final id = n.targetId;
  if (!Validators.isSafeId(id)) return null;
  return switch (n.kind) {
    NotificationKind.match => '/property/$id',
    NotificationKind.visit => '/listing/$id/visits',
    NotificationKind.listing => '/my-properties',
    NotificationKind.payment => '/rent/$id',
    NotificationKind.message => '/chat/$id',
    NotificationKind.other => null,
  };
}

class NotificationsScreen extends ConsumerWidget {
  const NotificationsScreen({super.key});
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final list = ref.watch(notificationsProvider);
    final t = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            ScreenHeader(title: 'Notifications', onBack: () => context.pop()),
            const Divider(color: AppColors.ink),
            Expanded(
              child: RefreshIndicator(
                color: AppColors.ink,
                onRefresh: () => ref.refresh(notificationsProvider.future),
                child: AsyncBody<List<AppNotification>>(
                  value: list,
                  onRetry: () => ref.invalidate(notificationsProvider),
                  data: (items) => items.isEmpty
                      ? ListView(children: const [SizedBox(height: 60), EmptyView(message: 'You are all caught up.', icon: Icons.notifications_none_rounded)])
                      : ListView.separated(
                          itemCount: items.length,
                          separatorBuilder: (_, __) => const Divider(),
                          itemBuilder: (c, i) {
                            final n = items[i];
                            return ListTile(
                              onTap: () {
                                ref.read(notificationsProvider.notifier).markRead(n);
                                final route = routeFor(n);
                                if (route != null) context.push(route);
                              },
                              leading: Container(
                                width: 10,
                                height: 10,
                                decoration: BoxDecoration(shape: BoxShape.circle, color: n.read ? Colors.transparent : AppColors.yellow),
                              ),
                              minLeadingWidth: 10,
                              title: Text(n.title, style: t.titleSmall),
                              subtitle: Text(n.body, style: t.bodySmall),
                              trailing: Text(timeAgo(n.createdAt), style: t.bodySmall),
                            );
                          },
                        ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
