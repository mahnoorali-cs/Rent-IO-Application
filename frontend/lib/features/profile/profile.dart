import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';

import '../../app/theme.dart';
import '../../core/security/file_guard.dart';
import '../../core/security/secure_screen.dart';
import '../../core/security/validators.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/inputs.dart';
import '../../core/widgets/media.dart';
import '../../core/widgets/property_card.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';
import '../auth/auth_controller.dart';
import '../properties/property_providers.dart';

class ProfileScreen extends ConsumerStatefulWidget {
  const ProfileScreen({super.key});
  @override
  ConsumerState<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends ConsumerState<ProfileScreen> {
  bool _uploading = false;

  Future<void> _avatar() async {
    try {
      final f = await ImagePicker().pickImage(source: ImageSource.gallery, imageQuality: 85, maxWidth: 1024);
      if (f == null) return;
      final ok = await FileGuard.image(f);
      setState(() => _uploading = true);
      final user = await ref.read(authRepositoryProvider).uploadAvatar(ok);
      ref.read(authControllerProvider.notifier).updateUser(user);
      if (mounted) showToast(context, 'Profile picture updated');
    } on FileRejected catch (e) {
      if (mounted) showToast(context, e.message);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  /// Optimistic preference update with rollback.
  Future<void> _pref(AppUser u, NotificationPrefs next, String label, bool on) async {
    final ctl = ref.read(authControllerProvider.notifier);
    ctl.updateUser(u.copyWith(prefs: next));
    try {
      ctl.updateUser(await ref.read(authRepositoryProvider).updatePrefs(next));
      if (mounted) showToast(context, '$label notifications ${on ? 'on' : 'off'}');
    } catch (e) {
      ctl.updateUser(u);
      if (mounted) showError(context, e);
    }
  }

  Future<void> _logout() async {
    final ok = await showDialog<bool>(
          context: context,
          builder: (c) => AlertDialog(title: const Text('Log out?'), actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
            TextButton(onPressed: () => Navigator.pop(c, true), child: const Text('Log out')),
          ],),
        ) ??
        false;
    if (!ok) return;
    await ref.read(authControllerProvider.notifier).logout();
    ref.invalidate(favouritesProvider);
  }

  @override
  Widget build(BuildContext context) {
    final u = ref.watch(currentUserProvider);
    if (u == null) return const LoadingView();
    final t = Theme.of(context).textTheme;
    Widget section(String s) => Container(
          width: double.infinity,
          color: AppColors.grey,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          child: Text(s, style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700, letterSpacing: .6)),
        );
    Widget pref(String label, bool value, NotificationPrefs Function(bool) next) => SwitchListTile(
          title: Text(label, style: const TextStyle(fontWeight: FontWeight.w600)),
          value: value,
          onChanged: (v) => _pref(u, next(v), label, v),
        );
    return SafeArea(
      child: ListView(
        children: [
          const ScreenHeader(title: 'Profile'),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
            child: Row(children: [
              Container(
                width: 64,
                height: 64,
                decoration: const BoxDecoration(color: AppColors.yellow, shape: BoxShape.circle, boxShadow: AppShadows.soft),
                clipBehavior: Clip.antiAlias,
                child: u.avatarUrl == null ? Center(child: Text(u.initials, style: t.titleLarge)) : AppImage(u.avatarUrl!),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(u.name, style: t.titleLarge),
                  const Gap(6),
                  AppButton.secondary('Change picture', icon: Icons.photo_camera_outlined, small: true, expand: false, loading: _uploading, onPressed: _avatar),
                ],),
              ),
            ],),
          ),
          section('ACCOUNT'),
          ListTile(
            title: Text('Phone number', style: t.bodySmall),
            subtitle: Text(maskPhone(u.phone), style: t.titleSmall),
            trailing: AppButton.secondary('Change', small: true, expand: false, onPressed: () => showAppSheet<void>(context, const ChangeContactSheet(phone: true))),
          ),
          const Divider(),
          ListTile(
            title: Text('Email', style: t.bodySmall),
            subtitle: Text(maskEmail(u.email), style: t.titleSmall),
            trailing: AppButton.secondary('Change', small: true, expand: false, onPressed: () => showAppSheet<void>(context, const ChangeContactSheet(phone: false))),
          ),
          section('NOTIFICATIONS'),
          pref('New matching properties', u.prefs.matches, (v) => u.prefs.copyWith(matches: v)),
          pref('Messages', u.prefs.messages, (v) => u.prefs.copyWith(messages: v)),
          pref('Visits', u.prefs.visits, (v) => u.prefs.copyWith(visits: v)),
          pref('Rent reminders', u.prefs.rent, (v) => u.prefs.copyWith(rent: v)),
          section('MORE'),
          ListTile(title: const Text('Favourites', style: TextStyle(fontWeight: FontWeight.w600)), trailing: const Icon(Icons.chevron_right_rounded), onTap: () => context.push('/favourites')),
          const Divider(),
          ListTile(title: const Text('Report a problem', style: TextStyle(fontWeight: FontWeight.w600)), trailing: const Icon(Icons.chevron_right_rounded), onTap: () => context.push('/report')),
          const Divider(),
          ListTile(title: const Text('Log out', style: TextStyle(fontWeight: FontWeight.w700, color: AppColors.redText)), onTap: _logout),
          const Gap(24),
        ],
      ),
    );
  }
}

/// Changing phone or email needs an OTP sent to the NEW contact.
class ChangeContactSheet extends ConsumerStatefulWidget {
  const ChangeContactSheet({super.key, required this.phone});
  final bool phone;
  @override
  ConsumerState<ChangeContactSheet> createState() => _ChangeContactSheetState();
}

class _ChangeContactSheetState extends ConsumerState<ChangeContactSheet> {
  final _form = GlobalKey<FormState>();
  final _value = TextEditingController();
  final _code = TextEditingController();
  String? _target;
  bool _busy = false;

  @override
  void dispose() {
    _value.dispose();
    _code.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (!_form.currentState!.validate()) return;
    setState(() => _busy = true);
    try {
      final repo = ref.read(authRepositoryProvider);
      final c = widget.phone
          ? await repo.requestContactChange(phone: Validators.normalizePkPhone(_value.text))
          : await repo.requestContactChange(email: _value.text.trim().toLowerCase());
      if (mounted) setState(() => _target = c.target);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _verify() async {
    final err = Validators.otp(_code.text);
    if (err != null) return showToast(context, err);
    setState(() => _busy = true);
    try {
      final user = await ref.read(authRepositoryProvider).confirmContactChange(target: _target!, code: _code.text);
      ref.read(authControllerProvider.notifier).updateUser(user);
      if (mounted) {
        Navigator.of(context).pop();
        showToast(context, widget.phone ? 'Phone number updated' : 'Email updated');
      }
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final label = widget.phone ? 'phone number' : 'email';
    return SecureScreen(
      child: Form(
        key: _form,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SheetHeader('Change $label'),
            if (_target == null) ...[
              AppTextField(
                label: 'New $label',
                controller: _value,
                maxLength: widget.phone ? 15 : 254,
                keyboardType: widget.phone ? TextInputType.phone : TextInputType.emailAddress,
                validator: widget.phone ? Validators.phone : Validators.email,
              ),
              const Gap(16),
              AppButton('Send code', loading: _busy, onPressed: _send),
            ] else ...[
              Text('Enter the 6-digit code sent to ${widget.phone ? maskPhone(_target!) : maskEmail(_target!)}', style: Theme.of(context).textTheme.bodySmall),
              const Gap(10),
              TextField(
                controller: _code,
                keyboardType: TextInputType.number,
                autofillHints: const [AutofillHints.oneTimeCode],
                inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(6)],
                decoration: const InputDecoration(hintText: '6-digit code'),
              ),
              const Gap(16),
              AppButton('Verify and update', loading: _busy, onPressed: _verify),
            ],
          ],
        ),
      ),
    );
  }
}

class FavouritesScreen extends ConsumerWidget {
  const FavouritesScreen({super.key});
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final favs = ref.watch(favouritesProvider);
    return Scaffold(
      body: SafeArea(
        child: Column(children: [
          ScreenHeader(title: 'Favourites', onBack: () => context.pop()),
          Expanded(
            child: AsyncBody<List<Property>>(
              value: favs,
              onRetry: () => ref.invalidate(favouritesProvider),
              data: (list) => list.isEmpty
                  ? const EmptyView(message: 'Tap the heart on a property to save it here.', icon: Icons.favorite_border_rounded)
                  : ListView.separated(
                      padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                      itemCount: list.length,
                      separatorBuilder: (_, __) => const Gap(14),
                      itemBuilder: (c, i) => PropertyCard(p: list[i], onTap: () => context.push('/property/${list[i].id}')),
                    ),
            ),
          ),
        ],),
      ),
    );
  }
}

class ReportScreen extends ConsumerStatefulWidget {
  const ReportScreen({super.key, this.propertyId});
  final String? propertyId;
  @override
  ConsumerState<ReportScreen> createState() => _ReportScreenState();
}

class _ReportScreenState extends ConsumerState<ReportScreen> {
  final _form = GlobalKey<FormState>();
  final _details = TextEditingController();
  late ReportReason _reason = widget.propertyId == null ? ReportReason.other : ReportReason.fake;
  bool _busy = false;
  bool _sent = false;

  @override
  void dispose() {
    _details.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() => _busy = true);
    try {
      await ref.read(reportRepositoryProvider).submit(reason: _reason, details: Validators.clean(_details.text), propertyId: widget.propertyId);
      if (mounted) setState(() => _sent = true);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: _sent
            ? Center(child: Padding(padding: const EdgeInsets.all(16), child: SuccessView(title: 'Report submitted', message: 'Our team will review it and get back to you.', buttonLabel: 'Done', onDone: () => context.pop())))
            : Column(children: [
                ScreenHeader(title: widget.propertyId == null ? 'Report a problem' : 'Report listing', onBack: () => context.pop()),
                Expanded(
                  child: Form(
                    key: _form,
                    child: ListView(
                      padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                      children: [
                        AppDropdown<ReportReason>(label: 'Reason', value: _reason, items: ReportReason.values, itemLabel: (r) => r.label, onChanged: (r) => setState(() => _reason = r)),
                        AppTextField(label: 'Details', controller: _details, maxLines: 6, maxLength: 1000, hint: 'Tell us what happened', validator: (v) => Validators.required(v, label: 'Details', max: 1000)),
                      ],
                    ),
                  ),
                ),
                BottomBar(child: AppButton('Submit report', loading: _busy, onPressed: _submit)),
              ],),
      ),
    );
  }
}
