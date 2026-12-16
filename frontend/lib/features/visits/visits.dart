import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/theme.dart';
import '../../core/security/validators.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/inputs.dart';
import '../../core/widgets/selectors.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';

final myVisitProvider = FutureProvider.autoDispose.family<VisitRequest?, String>((ref, propertyId) => ref.watch(visitRepositoryProvider).myRequest(propertyId));

/// Visit requests received for one of my listings, with landlord actions.
class PropertyVisits extends AutoDisposeFamilyAsyncNotifier<List<VisitRequest>, String> {
  @override
  Future<List<VisitRequest>> build(String propertyId) => ref.read(visitRepositoryProvider).forProperty(propertyId);

  Future<void> _run(Future<void> Function(VisitRepository r) action) async {
    await action(ref.read(visitRepositoryProvider));
    state = AsyncData(await ref.read(visitRepositoryProvider).forProperty(arg));
  }

  Future<void> schedule(String id, DateTime at) => _run((r) => r.schedule(id, at));
  Future<void> decline(String id) => _run((r) => r.decline(id));
  Future<void> cancel(String id) => _run((r) => r.cancel(id));
}

final propertyVisitsProvider = AsyncNotifierProvider.autoDispose.family<PropertyVisits, List<VisitRequest>, String>(PropertyVisits.new);

// ------------------------------------------------------ tenant: request
class RequestVisitSheet extends ConsumerStatefulWidget {
  const RequestVisitSheet({super.key, required this.propertyId});
  final String propertyId;
  @override
  ConsumerState<RequestVisitSheet> createState() => _RequestVisitSheetState();
}

class _RequestVisitSheetState extends ConsumerState<RequestVisitSheet> {
  DateTime _date = DateTime.now().add(const Duration(days: 1));
  TimeSlot _slot = TimeSlot.afternoon;
  final _note = TextEditingController();
  bool _busy = false;
  bool _sent = false;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final d = await showDatePicker(context: context, initialDate: _date, firstDate: now, lastDate: now.add(const Duration(days: 60)));
    if (d != null) setState(() => _date = d);
  }

  Future<void> _send() async {
    final noteErr = Validators.optionalText(_note.text, max: 300);
    if (noteErr != null) return showToast(context, noteErr);
    setState(() => _busy = true);
    try {
      await ref.read(visitRepositoryProvider).request(propertyId: widget.propertyId, date: _date, slot: _slot, note: Validators.clean(_note.text));
      ref.invalidate(myVisitProvider(widget.propertyId));
      if (mounted) setState(() => _sent = true);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_sent) {
      return SuccessView(title: 'Request sent', message: 'The landlord will set the exact time. You will get a notification.', buttonLabel: 'Back to property', onDone: () => Navigator.of(context).pop());
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SheetHeader('Request a visit'),
        Text('The landlord will set the exact time and confirm.', style: Theme.of(context).textTheme.bodySmall),
        const FieldLabel('Preferred date'),
        AppButton.secondary(dayMonth(_date), icon: Icons.calendar_month_outlined, onPressed: _pickDate),
        const FieldLabel('Preferred time'),
        ChoiceChips<TimeSlot>(options: TimeSlot.values, selected: _slot, labelOf: (s) => s.label, onSelected: (s) => setState(() => _slot = s)),
        AppTextField(label: 'Note (optional)', controller: _note, hint: 'e.g. family of four', maxLength: 300, maxLines: 3),
        const Gap(16),
        AppButton('Send visit request', loading: _busy, onPressed: _send),
      ],
    );
  }
}

class VisitStatusBanner extends StatelessWidget {
  const VisitStatusBanner({super.key, required this.visit});
  final VisitRequest visit;
  @override
  Widget build(BuildContext context) {
    final text = switch (visit.status) {
      VisitStatus.requested => 'Visit requested for ${dayMonth(visit.preferredDate)} (${visit.slot.label.toLowerCase()}). Waiting for the landlord to set the time.',
      VisitStatus.scheduled => 'Visit set: ${dayMonthTime(visit.scheduledAt ?? visit.preferredDate)}',
      VisitStatus.declined => 'The landlord declined your visit request.',
      VisitStatus.cancelled => 'Your visit was cancelled.',
    };
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: AppColors.cream, borderRadius: BorderRadius.circular(12)),
      child: Row(children: [const Icon(Icons.event_outlined, size: 18), const SizedBox(width: 8), Expanded(child: Text(text, style: const TextStyle(fontWeight: FontWeight.w600)))]),
    );
  }
}

// ---------------------------------------------------- landlord: manage
class VisitRequestsScreen extends ConsumerWidget {
  const VisitRequestsScreen({super.key, required this.propertyId, this.title});
  final String propertyId;
  final String? title;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final visits = ref.watch(propertyVisitsProvider(propertyId));
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            ScreenHeader(title: 'Visit requests', onBack: () => context.pop()),
            Expanded(
              child: AsyncBody<List<VisitRequest>>(
                value: visits,
                onRetry: () => ref.invalidate(propertyVisitsProvider(propertyId)),
                data: (list) => list.isEmpty
                    ? const EmptyView(message: 'No visit requests yet.', icon: Icons.event_busy_outlined)
                    : ListView.separated(
                        padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                        itemCount: list.length + 1,
                        separatorBuilder: (_, __) => const Gap(14),
                        itemBuilder: (c, i) => i == 0
                            ? Text(title ?? list.first.propertyTitle, style: Theme.of(context).textTheme.bodySmall)
                            : _VisitCard(visit: list[i - 1], propertyId: propertyId),
                      ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _VisitCard extends ConsumerStatefulWidget {
  const _VisitCard({required this.visit, required this.propertyId});
  final VisitRequest visit;
  final String propertyId;
  @override
  ConsumerState<_VisitCard> createState() => _VisitCardState();
}

class _VisitCardState extends ConsumerState<_VisitCard> {
  late DateTime _date = widget.visit.preferredDate;
  late TimeOfDay _time = switch (widget.visit.slot) {
    TimeSlot.morning => const TimeOfDay(hour: 11, minute: 0),
    TimeSlot.afternoon => const TimeOfDay(hour: 16, minute: 0),
    TimeSlot.evening => const TimeOfDay(hour: 18, minute: 0),
  };
  bool _busy = false;

  PropertyVisits get _ctl => ref.read(propertyVisitsProvider(widget.propertyId).notifier);

  Future<void> _do(Future<void> Function() action, String done) async {
    setState(() => _busy = true);
    try {
      await action();
      if (mounted) showToast(context, done);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<bool> _confirm(String title) async =>
      await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: Text(title),
          content: const Text('The visitor will be notified.'),
          actions: [TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Keep')), TextButton(onPressed: () => Navigator.pop(c, true), child: const Text('Yes'))],
        ),
      ) ??
      false;

  @override
  Widget build(BuildContext context) {
    final v = widget.visit;
    final t = Theme.of(context).textTheme;
    final (String label, Color color) = switch (v.status) {
      VisitStatus.requested => ('New request', AppColors.tagYellow),
      VisitStatus.scheduled => ('Visit set', AppColors.tagGreen),
      VisitStatus.declined => ('Declined', AppColors.grey),
      VisitStatus.cancelled => ('Cancelled', AppColors.grey),
    };
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [Expanded(child: Text(v.requesterName, style: t.titleSmall)), StatusTag(label, color: color)]),
          const Gap(3),
          if (v.status == VisitStatus.requested) ...[
            Text('Prefers ${dayMonth(v.preferredDate)}, ${v.slot.label.toLowerCase()}${v.note.isEmpty ? '' : ' · “${v.note}”'}', style: t.bodySmall),
            FieldRow([
              Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const FieldLabel('Date'),
                AppButton.secondary(dayMonth(_date), small: true, onPressed: () async {
                  final now = DateTime.now();
                  final d = await showDatePicker(context: context, initialDate: _date.isBefore(now) ? now : _date, firstDate: now, lastDate: now.add(const Duration(days: 60)));
                  if (d != null) setState(() => _date = d);
                },),
              ],),
              Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const FieldLabel('Time'),
                AppButton.secondary(_time.format(context), small: true, onPressed: () async {
                  final tm = await showTimePicker(context: context, initialTime: _time);
                  if (tm != null) setState(() => _time = tm);
                },),
              ],),
            ]),
            const Gap(12),
            Row(children: [
              Expanded(child: AppButton.secondary('Decline', small: true, loading: _busy, onPressed: () async {
                if (await _confirm('Decline this visit?')) await _do(() => _ctl.decline(v.id), 'Visit declined. ${v.requesterName} has been notified.');
              },),),
              const SizedBox(width: 8),
              Expanded(child: AppButton('Set visit', small: true, loading: _busy, onPressed: () => _do(
                    () => _ctl.schedule(v.id, DateTime(_date.year, _date.month, _date.day, _time.hour, _time.minute)),
                    'Visit set. ${v.requesterName} has been notified.',
                  ),),),
            ],),
          ] else if (v.status == VisitStatus.scheduled) ...[
            Row(children: [const Icon(Icons.event_outlined, size: 14, color: AppColors.muted), const SizedBox(width: 4), Text(dayMonthTime(v.scheduledAt ?? v.preferredDate), style: t.bodySmall)]),
            const Gap(12),
            AppButton.secondary('Cancel visit', small: true, loading: _busy, onPressed: () async {
              if (await _confirm('Cancel this visit?')) await _do(() => _ctl.cancel(v.id), 'Visit cancelled. ${v.requesterName} has been notified.');
            },),
          ] else
            Text(v.status == VisitStatus.declined ? 'You declined this request.' : 'This visit was cancelled.', style: t.bodySmall),
        ],
      ),
    );
  }
}
