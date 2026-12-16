import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/theme.dart';
import '../../core/security/secure_screen.dart';
import '../../core/security/validators.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/inputs.dart';
import '../../core/widgets/selectors.dart';
import 'auth_controller.dart';

class _Logo extends StatelessWidget {
  const _Logo();
  @override
  Widget build(BuildContext context) => Container(
        width: 56,
        height: 56,
        decoration: BoxDecoration(color: AppColors.yellow, borderRadius: BorderRadius.circular(16), boxShadow: AppShadows.soft),
        child: const Icon(Icons.home_outlined, size: 30),
      );
}

class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});
  @override
  Widget build(BuildContext context) => const Scaffold(body: Center(child: _Logo()));
}

// ------------------------------------------------------------- sign up
class SignupScreen extends ConsumerStatefulWidget {
  const SignupScreen({super.key});
  @override
  ConsumerState<SignupScreen> createState() => _SignupScreenState();
}

class _SignupScreenState extends ConsumerState<SignupScreen> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _phone = TextEditingController();
  final _email = TextEditingController();
  bool _busy = false;

  @override
  void dispose() {
    _name.dispose();
    _phone.dispose();
    _email.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() => _busy = true);
    try {
      await ref.read(authControllerProvider.notifier).signup(
            name: Validators.clean(_name.text),
            phone: Validators.normalizePkPhone(_phone.text)!,
            email: _email.text.trim().toLowerCase(),
          );
      if (mounted) context.push('/otp');
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: Form(
                key: _form,
                child: AutofillGroup(
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(20, 28, 20, 20),
                    children: [
                      const Align(alignment: Alignment.centerLeft, child: _Logo()),
                      const Gap(10),
                      Text('Rent IO', style: t.headlineMedium),
                      Text('Create account', style: t.titleLarge),
                      Text('Sign up with your phone number and email.', style: t.bodySmall),
                      AppTextField(label: 'Full name', controller: _name, validator: Validators.name, maxLength: 60, autofillHints: const [AutofillHints.name]),
                      AppTextField(label: 'Phone number', controller: _phone, hint: '03XX XXXXXXX', validator: Validators.phone, maxLength: 15, keyboardType: TextInputType.phone, autofillHints: const [AutofillHints.telephoneNumber]),
                      AppTextField(label: 'Email', controller: _email, validator: Validators.email, maxLength: 254, keyboardType: TextInputType.emailAddress, autofillHints: const [AutofillHints.email], textInputAction: TextInputAction.done),
                    ],
                  ),
                ),
              ),
            ),
            BottomBar(
              child: Column(
                children: [
                  AppButton('Continue', loading: _busy, onPressed: _submit),
                  const Gap(10),
                  TextButton(onPressed: () => context.go('/login'), child: const Text('Already have an account? Log in', style: TextStyle(color: AppColors.ink, fontWeight: FontWeight.w700))),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// --------------------------------------------------------------- log in
enum _LoginBy { phone, email }

class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key});
  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  final _form = GlobalKey<FormState>();
  final _value = TextEditingController();
  _LoginBy _by = _LoginBy.phone;
  bool _busy = false;

  @override
  void dispose() {
    _value.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() => _busy = true);
    try {
      final target = _by == _LoginBy.phone ? Validators.normalizePkPhone(_value.text)! : _value.text.trim().toLowerCase();
      await ref.read(authControllerProvider.notifier).requestOtp(target);
      if (mounted) context.push('/otp');
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final phone = _by == _LoginBy.phone;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: Form(
                key: _form,
                child: ListView(
                  padding: const EdgeInsets.fromLTRB(20, 28, 20, 20),
                  children: [
                    const Align(alignment: Alignment.centerLeft, child: _Logo()),
                    const Gap(10),
                    Text('Welcome back', style: t.headlineMedium),
                    Text('Log in with a one-time code.', style: t.bodySmall),
                    const Gap(12),
                    Segmented<_LoginBy>(
                      options: _LoginBy.values,
                      selected: _by,
                      labelOf: (b) => b == _LoginBy.phone ? 'Phone' : 'Email',
                      onSelected: (b) => setState(() {
                        _by = b;
                        _value.clear();
                      }),
                    ),
                    AppTextField(
                      key: ValueKey(_by),
                      label: phone ? 'Phone number' : 'Email',
                      controller: _value,
                      hint: phone ? '03XX XXXXXXX' : 'you@email.com',
                      validator: phone ? Validators.phone : Validators.email,
                      maxLength: phone ? 15 : 254,
                      keyboardType: phone ? TextInputType.phone : TextInputType.emailAddress,
                      autofillHints: [phone ? AutofillHints.telephoneNumber : AutofillHints.email],
                      textInputAction: TextInputAction.done,
                    ),
                  ],
                ),
              ),
            ),
            BottomBar(
              child: Column(
                children: [
                  AppButton('Send code', loading: _busy, onPressed: _submit),
                  const Gap(10),
                  TextButton(onPressed: () => context.go('/signup'), child: const Text('New here? Create account', style: TextStyle(color: AppColors.ink, fontWeight: FontWeight.w700))),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ------------------------------------------------------------------ OTP
class OtpScreen extends ConsumerStatefulWidget {
  const OtpScreen({super.key});
  @override
  ConsumerState<OtpScreen> createState() => _OtpScreenState();
}

class _OtpScreenState extends ConsumerState<OtpScreen> {
  final _code = TextEditingController();
  Timer? _ticker;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _ticker?.cancel();
    _code.dispose();
    super.dispose();
  }

  Future<void> _verify() async {
    final err = Validators.otp(_code.text);
    if (err != null) {
      setState(() => _error = err);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(authControllerProvider.notifier).verify(_code.text);
      // Router redirect moves to /home once signed in.
    } catch (e) {
      _code.clear();
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _resend() async {
    try {
      await ref.read(authControllerProvider.notifier).resend();
      if (mounted) showToast(context, 'A new code has been sent');
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(authControllerProvider);
    final t = Theme.of(context).textTheme;
    final target = s.otpTarget ?? '';
    final masked = target.contains('@') ? maskEmail(target) : maskPhone(target);
    final wait = s.resendAt == null ? 0 : s.resendAt!.difference(DateTime.now()).inSeconds.clamp(0, 999);
    return SecureScreen(
      child: Scaffold(
        body: SafeArea(
          child: Column(
            children: [
              ScreenHeader(title: '', onBack: () => context.canPop() ? context.pop() : context.go('/login')),
              Expanded(
                child: ListView(
                  padding: const EdgeInsets.symmetric(horizontal: 20),
                  children: [
                    Text('Enter code', style: t.headlineMedium),
                    const Gap(4),
                    Text('We sent a 6-digit code to $masked', style: t.bodySmall),
                    const Gap(16),
                    TextField(
                      controller: _code,
                      autofocus: true,
                      enabled: !s.isLocked,
                      keyboardType: TextInputType.number,
                      textAlign: TextAlign.center,
                      autofillHints: const [AutofillHints.oneTimeCode],
                      inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(6)],
                      style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w700, letterSpacing: 14),
                      decoration: InputDecoration(hintText: '••••••', errorText: _error),
                      onChanged: (v) {
                        if (v.length == 6 && !_busy) _verify();
                      },
                    ),
                    const Gap(12),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: AppButton.secondary(wait > 0 ? 'Resend code in 0:${wait.toString().padLeft(2, '0')}' : 'Resend code', small: true, expand: false, onPressed: wait > 0 || s.isLocked ? null : _resend),
                    ),
                    if (s.isLocked) ...[const Gap(12), Text('Too many attempts. Please wait a few minutes.', style: t.bodySmall?.copyWith(color: AppColors.redText))],
                  ],
                ),
              ),
              BottomBar(child: AppButton('Verify', loading: _busy, onPressed: s.isLocked ? null : _verify)),
            ],
          ),
        ),
      ),
    );
  }
}
