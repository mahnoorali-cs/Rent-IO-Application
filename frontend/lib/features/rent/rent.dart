import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';

import '../../app/theme.dart';
import '../../core/security/file_guard.dart';
import '../../core/security/secure_screen.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/selectors.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';

final rentalsProvider = FutureProvider<List<Rental>>((ref) => ref.watch(rentRepositoryProvider).rentals());

/// One rent record. Every action returns the updated record from the server,
/// which is the only source of truth for who may do what (tenant pays,
/// landlord confirms) — the buttons shown here are just a reflection of that.
class RentalController extends AutoDisposeFamilyAsyncNotifier<Rental, String> {
  @override
  Future<Rental> build(String id) => ref.read(rentRepositoryProvider).get(id);

  Future<void> _apply(Future<Rental> Function(RentRepository r) f) async {
    state = AsyncData(await f(ref.read(rentRepositoryProvider)));
    ref.invalidate(rentalsProvider);
  }

  Future<void> payOnline(DateTime m, XFile receipt) => _apply((r) => r.payOnline(arg, m, receipt));
  Future<void> payCash(DateTime m) => _apply((r) => r.payCash(arg, m));
  Future<void> confirm(DateTime m) => _apply((r) => r.confirm(arg, m));
  Future<void> reject(DateTime m) => _apply((r) => r.reject(arg, m));
  Future<void> remind() => ref.read(rentRepositoryProvider).remind(arg);
}

final rentalProvider = AsyncNotifierProvider.autoDispose.family<RentalController, Rental, String>(RentalController.new);

class RentRecordScreen extends ConsumerWidget {
  const RentRecordScreen({super.key, required this.id});
  final String id;
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final rental = ref.watch(rentalProvider(id));
    return SecureScreen(
      child: Scaffold(
        body: SafeArea(
          child: AsyncBody<Rental>(
            value: rental,
            onRetry: () => ref.invalidate(rentalProvider(id)),
            data: (r) => Column(
              children: [
                ScreenHeader(
                  title: 'Rent record',
                  onBack: () => context.pop(),
                  trailing: StatusTag(r.role == RentRole.landlord ? 'Landlord' : 'Tenant', color: AppColors.yellow),
                ),
                Expanded(
                  child: RefreshIndicator(
                    color: AppColors.ink,
                    onRefresh: () => ref.refresh(rentalProvider(id).future),
                    child: ListView(
                      padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                      children: [
                        Text(r.propertyTitle, style: Theme.of(context).textTheme.titleSmall),
                        Text('${r.role == RentRole.landlord ? 'Tenant' : 'Landlord'}: ${r.otherPartyName} · ${pkr(r.monthlyRent)}/month · due on the ${r.dueDay}${_suffix(r.dueDay)}', style: Theme.of(context).textTheme.bodySmall),
                        const Gap(12),
                        _Calendar(r: r),
                        const Gap(12),
                        if (r.current != null) _CurrentMonth(r: r, m: r.current!),
                        const Gap(14),
                        _History(r: r),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

String _suffix(int d) => (d >= 11 && d <= 13) ? 'th' : switch (d % 10) { 1 => 'st', 2 => 'nd', 3 => 'rd', _ => 'th' };

(String, Color) _look(PaymentStatus s) => switch (s) {
      PaymentStatus.paid => ('Paid', AppColors.tagGreen),
      PaymentStatus.awaiting => ('Awaiting', AppColors.tagYellow),
      PaymentStatus.due => ('Due', AppColors.tagRed),
      PaymentStatus.upcoming => ('Upcoming', Colors.white),
    };

class _Calendar extends StatelessWidget {
  const _Calendar({required this.r});
  final Rental r;
  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final first = r.months.isEmpty ? r.since : r.months.first.month;
    final last = r.months.isEmpty ? r.since : r.months.last.month;
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            const Icon(Icons.calendar_month_outlined, size: 16),
            const SizedBox(width: 6),
            Expanded(child: Text('${monthYear(first)} – ${monthYear(last)}', style: t.titleSmall)),
            Text('${r.paidCount} of ${r.months.length} paid', style: t.bodySmall),
          ],),
          const Gap(10),
          GridView.count(
            crossAxisCount: 4,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 6,
            crossAxisSpacing: 6,
            childAspectRatio: 1.45,
            children: [
              for (final m in r.months)
                Semantics(
                  label: '${monthYear(m.month)}: ${m.status.label}',
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 5),
                    decoration: BoxDecoration(
                      color: _look(m.status).$2,
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: m.status == PaymentStatus.upcoming ? const Color(0xFFAAAAAA) : AppColors.ink, width: 2),
                    ),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisAlignment: MainAxisAlignment.center, children: [
                      Text(shortMonth(m.month), style: const TextStyle(fontWeight: FontWeight.w700)),
                      Text(_look(m.status).$1, style: const TextStyle(fontSize: 10, fontWeight: FontWeight.w600)),
                    ],),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _CurrentMonth extends ConsumerStatefulWidget {
  const _CurrentMonth({required this.r, required this.m});
  final Rental r;
  final RentMonth m;
  @override
  ConsumerState<_CurrentMonth> createState() => _CurrentMonthState();
}

class _CurrentMonthState extends ConsumerState<_CurrentMonth> {
  PayMethod _method = PayMethod.online;
  XFile? _receipt;
  bool _busy = false;

  RentalController get _ctl => ref.read(rentalProvider(widget.r.id).notifier);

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

  Future<void> _pickReceipt() async {
    try {
      final f = await ImagePicker().pickImage(source: ImageSource.gallery, imageQuality: 85, maxWidth: 2048);
      if (f == null) return;
      final ok = await FileGuard.image(f);
      setState(() => _receipt = ok);
    } on FileRejected catch (e) {
      if (mounted) showToast(context, e.message);
    }
  }

  Future<bool> _sure(String title, String body) async =>
      await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(title: Text(title), content: Text(body), actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
          TextButton(onPressed: () => Navigator.pop(c, true), child: const Text('Confirm')),
        ],),
      ) ??
      false;

  @override
  Widget build(BuildContext context) {
    final r = widget.r, m = widget.m;
    final t = Theme.of(context).textTheme;
    final tenant = r.role == RentRole.tenant;
    final (label, color) = switch (m.status) {
      PaymentStatus.awaiting => ('Awaiting confirmation', AppColors.tagYellow),
      _ => _look(m.status),
    };
    final children = <Widget>[];
    if (tenant && m.status == PaymentStatus.due) {
      children.addAll([
        Text('How did you pay?', style: t.bodySmall),
        const Gap(8),
        Segmented<PayMethod>(options: PayMethod.values, selected: _method, labelOf: (x) => x.label, onSelected: (x) => setState(() => _method = x)),
        const Gap(8),
        if (_method == PayMethod.online)
          _receipt == null
              ? AppButton.secondary('Upload receipt or screenshot', icon: Icons.upload_file_outlined, onPressed: _pickReceipt)
              : Container(
                  padding: const EdgeInsets.all(8),
                  decoration: BoxDecoration(color: AppColors.grey, borderRadius: BorderRadius.circular(10)),
                  child: Row(children: [
                    const Icon(Icons.check_circle_outline),
                    const SizedBox(width: 8),
                    Expanded(child: Text(_receipt!.name, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700))),
                    AppButton.secondary('Remove', small: true, expand: false, onPressed: () => setState(() => _receipt = null)),
                  ],),
                )
        else
          Text('Your landlord will be asked to confirm that the cash was received.', style: t.bodySmall),
        const Gap(10),
        AppButton('Submit payment', loading: _busy, onPressed: () {
          if (_method == PayMethod.online) {
            if (_receipt == null) return showToast(context, 'Please upload the receipt first');
            _do(() => _ctl.payOnline(m.month, _receipt!), '${monthYear(m.month)} marked Paid. Landlord notified.');
          } else {
            _do(() => _ctl.payCash(m.month), 'Sent to your landlord to confirm');
          }
        },),
      ]);
    } else if (tenant && m.status == PaymentStatus.awaiting) {
      children.add(Text('Paid in cash. Waiting for ${r.otherPartyName} to confirm.'));
    } else if (!tenant && m.status == PaymentStatus.awaiting) {
      children.addAll([
        Text.rich(TextSpan(children: [
          TextSpan(text: '${r.otherPartyName} says they paid '),
          TextSpan(text: '${pkr(r.monthlyRent)} in cash', style: const TextStyle(fontWeight: FontWeight.w700)),
          if (m.paidOn != null) TextSpan(text: ' on ${dayMonth(m.paidOn!)}'),
          const TextSpan(text: '.'),
        ],),),
        const Gap(10),
        Row(children: [
          Expanded(child: AppButton.secondary('Not received', small: true, loading: _busy, onPressed: () async {
            if (await _sure('Mark as not received?', '${r.otherPartyName} will be told the payment was not received.')) {
              await _do(() => _ctl.reject(m.month), '${r.otherPartyName} has been told the payment was not received');
            }
          },),),
          const SizedBox(width: 8),
          Expanded(child: AppButton('Confirm received', small: true, loading: _busy, onPressed: () async {
            if (await _sure('Confirm cash received?', 'This month will be marked Paid for both of you. This cannot be undone.')) {
              await _do(() => _ctl.confirm(m.month), '${monthYear(m.month)} marked Paid for both of you');
            }
          },),),
        ],),
      ]);
    } else if (!tenant && m.status == PaymentStatus.due) {
      children.addAll([
        const Text('Not paid yet. The tenant gets a reminder on the due date.'),
        const Gap(10),
        AppButton.secondary('Send reminder', small: true, loading: _busy, onPressed: () => _do(_ctl.remind, 'Reminder sent to ${r.otherPartyName}')),
      ]);
    }
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [Expanded(child: Text(monthYear(m.month), style: t.titleSmall)), StatusTag(label, color: color)]),
          const Gap(8),
          ...children,
        ],
      ),
    );
  }
}

class _History extends StatelessWidget {
  const _History({required this.r});
  final Rental r;
  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final paid = r.months.where((m) => m.status == PaymentStatus.paid).toList().reversed.toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('History', style: t.titleMedium),
        const Gap(6),
        if (paid.isEmpty)
          Text('No payments yet.', style: t.bodySmall)
        else
          Container(
            decoration: BoxDecoration(borderRadius: AppRadius.card, border: Border.all(color: AppColors.ink, width: 2)),
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: Column(children: [
              for (var i = 0; i < paid.length; i++)
                Container(
                  constraints: const BoxConstraints(minHeight: 46),
                  decoration: BoxDecoration(border: i == paid.length - 1 ? null : const Border(bottom: BorderSide(color: AppColors.line, width: 2))),
                  child: Row(children: [
                    Expanded(
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisAlignment: MainAxisAlignment.center, children: [
                        Text(monthYear(paid[i].month), style: t.titleSmall),
                        Text(
                          paid[i].method == PayMethod.cash
                              ? 'Cash · confirmed by ${r.role == RentRole.landlord ? 'you' : 'landlord'}'
                              : 'Online · receipt${paid[i].paidOn == null ? '' : ' · ${dayMonth(paid[i].paidOn!)}'}',
                          style: t.bodySmall,
                        ),
                      ],),
                    ),
                    const StatusTag('Paid', color: AppColors.tagGreen),
                  ],),
                ),
            ],),
          ),
      ],
    );
  }
}
