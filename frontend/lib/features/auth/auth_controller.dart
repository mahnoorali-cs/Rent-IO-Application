import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_exception.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';

enum AuthStatus { unknown, signedOut, signedIn }

class AuthState {
  const AuthState({this.status = AuthStatus.unknown, this.user, this.otpTarget, this.resendAt, this.failedAttempts = 0, this.lockedUntil});
  final AuthStatus status;
  final AppUser? user;
  final String? otpTarget;
  final DateTime? resendAt;
  final int failedAttempts;
  final DateTime? lockedUntil;

  bool get isLocked => lockedUntil != null && lockedUntil!.isAfter(DateTime.now());

  AuthState copyWith({AuthStatus? status, AppUser? user, String? otpTarget, DateTime? resendAt, int? failedAttempts, DateTime? Function()? lockedUntil}) => AuthState(
        status: status ?? this.status,
        user: user ?? this.user,
        otpTarget: otpTarget ?? this.otpTarget,
        resendAt: resendAt ?? this.resendAt,
        failedAttempts: failedAttempts ?? this.failedAttempts,
        lockedUntil: lockedUntil != null ? lockedUntil() : this.lockedUntil,
      );
}

/// Session state machine: unknown → (restore) → signedOut ⇄ signedIn.
/// OTP attempts are limited on the client as well (5 tries, then 5-minute
/// lock); the API enforces its own rate limits regardless.
class AuthController extends Notifier<AuthState> {
  static const maxAttempts = 5;
  static const lockFor = Duration(minutes: 5);

  AuthRepository get _repo => ref.read(authRepositoryProvider);

  @override
  AuthState build() {
    Future.microtask(_restore);
    return const AuthState();
  }

  Future<void> _restore() async {
    try {
      final user = await _repo.restoreSession();
      state = user == null ? const AuthState(status: AuthStatus.signedOut) : AuthState(status: AuthStatus.signedIn, user: user);
    } catch (_) {
      state = const AuthState(status: AuthStatus.signedOut);
    }
  }

  void _challenge(OtpChallenge c) {
    state = state.copyWith(otpTarget: c.target, resendAt: DateTime.now().add(c.resendAfter), failedAttempts: 0, lockedUntil: () => null);
  }

  Future<void> signup({required String name, required String phone, required String email}) async =>
      _challenge(await _repo.signup(name: name, phone: phone, email: email));

  Future<void> requestOtp(String target) async => _challenge(await _repo.sendOtp(target));

  Future<void> resend() async {
    final t = state.otpTarget;
    if (t == null) throw ApiException('Start again from log in.');
    if (state.resendAt != null && state.resendAt!.isAfter(DateTime.now())) {
      throw ApiException('Please wait before requesting a new code.');
    }
    _challenge(await _repo.sendOtp(t));
  }

  Future<void> verify(String code) async {
    final t = state.otpTarget;
    if (t == null) throw ApiException('Start again from log in.');
    if (state.isLocked) throw ApiException('Too many attempts. Try again in a few minutes.');
    try {
      final user = await _repo.verifyOtp(target: t, code: code);
      state = AuthState(status: AuthStatus.signedIn, user: user);
    } on ApiException catch (e) {
      final attempts = state.failedAttempts + 1;
      final lock = attempts >= maxAttempts || e.isRateLimited;
      state = state.copyWith(failedAttempts: lock ? 0 : attempts, lockedUntil: () => lock ? DateTime.now().add(lockFor) : null);
      if (lock) throw ApiException('Too many attempts. Try again in 5 minutes.');
      rethrow;
    }
  }

  void updateUser(AppUser user) => state = state.copyWith(user: user);

  Future<void> logout() async {
    await _repo.logout();
    state = const AuthState(status: AuthStatus.signedOut);
  }

  /// Called by the API client when the refresh token is no longer valid.
  void sessionExpired() {
    if (state.status == AuthStatus.signedIn) state = const AuthState(status: AuthStatus.signedOut);
  }
}

final authControllerProvider = NotifierProvider<AuthController, AuthState>(AuthController.new);

final currentUserProvider = Provider<AppUser?>((ref) => ref.watch(authControllerProvider).user);
