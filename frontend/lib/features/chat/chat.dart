import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/theme.dart';
import '../../core/security/validators.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/media.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';

final threadsProvider = FutureProvider.autoDispose<List<ChatThread>>((ref) => ref.watch(chatRepositoryProvider).threads());
final threadProvider = FutureProvider.autoDispose.family<ChatThread, String>((ref, id) => ref.watch(chatRepositoryProvider).thread(id));

/// Messages of one conversation. Polls every 5 s while the screen is open
/// (swap for a WebSocket later) and sends with an optimistic bubble.
class ChatMessages extends AutoDisposeFamilyAsyncNotifier<List<ChatMessage>, String> {
  Timer? _poll;

  @override
  Future<List<ChatMessage>> build(String threadId) async {
    _poll?.cancel();
    _poll = Timer.periodic(const Duration(seconds: 5), (_) => _refresh());
    ref.onDispose(() => _poll?.cancel());
    return ref.read(chatRepositoryProvider).messages(threadId);
  }

  Future<void> _refresh() async {
    try {
      final fresh = await ref.read(chatRepositoryProvider).messages(arg);
      final pending = (state.valueOrNull ?? const <ChatMessage>[]).where((m) => m.pending);
      state = AsyncData([...fresh, ...pending]);
    } catch (_) {/* keep current */}
  }

  Future<void> send(String text) async {
    final temp = ChatMessage(id: 'tmp-${DateTime.now().microsecondsSinceEpoch}', text: text, mine: true, sentAt: DateTime.now(), pending: true);
    final before = state.valueOrNull ?? const <ChatMessage>[];
    state = AsyncData([...before, temp]);
    try {
      final sent = await ref.read(chatRepositoryProvider).send(arg, text);
      state = AsyncData([for (final m in state.valueOrNull ?? const <ChatMessage>[]) if (m.id != temp.id) m, sent]);
      ref.invalidate(threadsProvider);
    } catch (e) {
      state = AsyncData([for (final m in state.valueOrNull ?? const <ChatMessage>[]) if (m.id != temp.id) m]);
      rethrow;
    }
  }
}

final chatMessagesProvider = AsyncNotifierProvider.autoDispose.family<ChatMessages, List<ChatMessage>, String>(ChatMessages.new);

class ChatsScreen extends ConsumerWidget {
  const ChatsScreen({super.key});
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final threads = ref.watch(threadsProvider);
    final t = Theme.of(context).textTheme;
    return SafeArea(
      child: Column(
        children: [
          const ScreenHeader(title: 'Chats'),
          const Divider(color: AppColors.ink),
          Expanded(
            child: RefreshIndicator(
              color: AppColors.ink,
              onRefresh: () => ref.refresh(threadsProvider.future),
              child: AsyncBody<List<ChatThread>>(
                value: threads,
                onRetry: () => ref.invalidate(threadsProvider),
                data: (list) => list.isEmpty
                    ? ListView(children: const [SizedBox(height: 60), EmptyView(message: 'No conversations yet.\nChat with a landlord from any property.', icon: Icons.chat_bubble_outline)])
                    : ListView.separated(
                        itemCount: list.length,
                        separatorBuilder: (_, __) => const Divider(),
                        itemBuilder: (c, i) {
                          final th = list[i];
                          return ListTile(
                            minVerticalPadding: 12,
                            onTap: () => context.push('/chat/${th.id}'),
                            leading: CircleAvatar(radius: 22, backgroundColor: AppColors.grey, child: Text(th.otherName.isEmpty ? '?' : th.otherName[0], style: const TextStyle(fontWeight: FontWeight.w700, color: AppColors.ink))),
                            title: Text.rich(TextSpan(children: [TextSpan(text: th.otherName, style: t.titleSmall), TextSpan(text: ' · ${th.otherRole}', style: t.bodySmall)])),
                            subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                              Text(th.propertyTitle, style: t.bodySmall),
                              Text(th.lastMessage, maxLines: 1, overflow: TextOverflow.ellipsis, style: t.bodyMedium),
                            ],),
                            trailing: th.unread > 0
                                ? Container(
                                    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                                    decoration: BoxDecoration(color: AppColors.yellow, borderRadius: BorderRadius.circular(99)),
                                    child: Text('${th.unread}', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 11)),
                                  )
                                : Text(timeAgo(th.updatedAt), style: t.bodySmall),
                          );
                        },
                      ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class ChatScreen extends ConsumerStatefulWidget {
  const ChatScreen({super.key, required this.threadId});
  final String threadId;
  @override
  ConsumerState<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends ConsumerState<ChatScreen> {
  final _text = TextEditingController();
  final _scroll = ScrollController();
  bool _sending = false;

  @override
  void dispose() {
    _text.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final text = Validators.clean(_text.text);
    if (text.isEmpty || _sending) return;
    if (text.length > 1000) return showToast(context, 'Message is too long');
    setState(() => _sending = true);
    _text.clear();
    try {
      await ref.read(chatMessagesProvider(widget.threadId).notifier).send(text);
    } catch (e) {
      _text.text = text;
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final thread = ref.watch(threadProvider(widget.threadId)).valueOrNull;
    final messages = ref.watch(chatMessagesProvider(widget.threadId));
    final t = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            ScreenHeader(
              title: thread?.otherName ?? 'Chat',
              onBack: () => context.pop(),
              trailing: RoundIconButton(
                icon: Icons.call_outlined,
                tooltip: 'Open property to call',
                onPressed: thread == null ? null : () => context.push('/property/${thread.propertyId}'),
              ),
            ),
            if (thread != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                child: InkWell(
                  borderRadius: BorderRadius.circular(12),
                  onTap: () => context.push('/property/${thread.propertyId}'),
                  child: Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(color: const Color(0xFFFAFAF7), borderRadius: BorderRadius.circular(12), border: Border.all(color: AppColors.ink, width: 2)),
                    child: Row(children: [
                      SizedBox(width: 52, height: 38, child: AppImage(thread.propertyPhoto, radius: 8)),
                      const SizedBox(width: 10),
                      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(thread.propertyTitle, style: t.titleSmall, maxLines: 1, overflow: TextOverflow.ellipsis), Text('${pkr(thread.propertyRent)}/month', style: t.bodySmall)])),
                      const Icon(Icons.chevron_right_rounded),
                    ],),
                  ),
                ),
              ),
            Container(
              width: double.infinity,
              margin: const EdgeInsets.symmetric(horizontal: 16),
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(color: AppColors.cream, borderRadius: BorderRadius.circular(10)),
              child: const Text('For your safety, never pay a token or advance before visiting the property.', style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600)),
            ),
            Expanded(
              child: AsyncBody<List<ChatMessage>>(
                value: messages,
                onRetry: () => ref.invalidate(chatMessagesProvider(widget.threadId)),
                data: (list) => ListView.builder(
                  controller: _scroll,
                  reverse: true,
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
                  itemCount: list.length,
                  itemBuilder: (c, i) {
                    final m = list[list.length - 1 - i];
                    return Align(
                      alignment: m.mine ? Alignment.centerRight : Alignment.centerLeft,
                      child: Container(
                        margin: const EdgeInsets.only(bottom: 8),
                        constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * .75),
                        padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 8),
                        decoration: BoxDecoration(
                          color: m.mine ? AppColors.yellow : AppColors.grey,
                          borderRadius: BorderRadius.only(
                            topLeft: const Radius.circular(14),
                            topRight: const Radius.circular(14),
                            bottomLeft: Radius.circular(m.mine ? 14 : 4),
                            bottomRight: Radius.circular(m.mine ? 4 : 14),
                          ),
                          boxShadow: m.mine ? AppShadows.soft : null,
                        ),
                        child: Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                          // Plain Text only: message content is never parsed as markup or links.
                          Text(m.text),
                          const SizedBox(height: 2),
                          Text(m.pending ? 'Sending…' : timeAgo(m.sentAt), style: const TextStyle(fontSize: 10, color: AppColors.muted)),
                        ],),
                      ),
                    );
                  },
                ),
              ),
            ),
            BottomBar(
              child: Row(children: [
                Expanded(
                  child: TextField(
                    controller: _text,
                    minLines: 1,
                    maxLines: 4,
                    inputFormatters: [Validators.maxLen(1000)],
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _send(),
                    decoration: const InputDecoration(hintText: 'Type a message'),
                  ),
                ),
                const SizedBox(width: 8),
                AppButton('Send', expand: false, loading: _sending, onPressed: _send),
              ],),
            ),
          ],
        ),
      ),
    );
  }
}

/// Used by "Call" when the number is already known.
Future<void> dial(String phone) => launchUrl(Uri(scheme: 'tel', path: phone.replaceAll(RegExp(r'[^\d+]'), '')));
