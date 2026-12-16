import 'package:flutter/services.dart';

/// Client-side validation. It improves UX and stops malformed input early;
/// the Django API re-validates everything because a client can be bypassed.
class Validators {
  Validators._();

  static final _name = RegExp(r"^[\p{L} .'-]{2,60}$", unicode: true);
  static final _email = RegExp(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,185}\.[A-Za-z]{2,24}$");
  static final _otp = RegExp(r'^\d{6}$');
  static final _id = RegExp(r'^[A-Za-z0-9_-]{1,64}$');
  static final _control = RegExp(r'[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F\u200B-\u200F\u202A-\u202E\u2066-\u2069]');

  static String? name(String? v) {
    final s = clean(v);
    if (s.isEmpty) return 'Enter your full name';
    if (!_name.hasMatch(s)) return 'Use 2–60 letters only';
    return null;
  }

  /// Accepts 03XXXXXXXXX, 3XXXXXXXXX, +923XXXXXXXXX or 923XXXXXXXXX.
  static String? normalizePkPhone(String? v) {
    final digits = (v ?? '').replaceAll(RegExp(r'[\s-]'), '');
    final m = RegExp(r'^(?:\+?92|0)?(3\d{9})$').firstMatch(digits);
    return m == null ? null : '+92${m.group(1)}';
  }

  static String? phone(String? v) =>
      normalizePkPhone(v) == null ? 'Enter a valid Pakistani mobile number (03XX XXXXXXX)' : null;

  static String? email(String? v) {
    final s = (v ?? '').trim();
    if (s.isEmpty) return 'Enter your email';
    if (s.length > 254 || !_email.hasMatch(s)) return 'Enter a valid email';
    return null;
  }

  static String? otp(String? v) => _otp.hasMatch(v ?? '') ? null : 'Enter the 6-digit code';

  static String? required(String? v, {String label = 'This field', int max = 100}) {
    final s = clean(v);
    if (s.isEmpty) return '$label is required';
    if (s.length > max) return '$label is too long (max $max)';
    return null;
  }

  static String? optionalText(String? v, {int max = 1000}) =>
      clean(v).length > max ? 'Too long (max $max characters)' : null;

  static String? money(String? v, {int min = 1000, int max = 10000000, String label = 'Amount'}) {
    final n = int.tryParse((v ?? '').replaceAll(',', ''));
    if (n == null) return 'Enter $label in PKR';
    if (n < min || n > max) return '$label must be between $min and $max';
    return null;
  }

  static String? positiveNumber(String? v, {double max = 100000, String label = 'Value'}) {
    final n = double.tryParse((v ?? '').trim());
    if (n == null || n <= 0 || n > max) return 'Enter a valid $label';
    return null;
  }

  static String? smallInt(String? v, {int min = 0, int max = 50, String label = 'Value'}) {
    final n = int.tryParse((v ?? '').trim());
    if (n == null || n < min || n > max) return '$label must be $min–$max';
    return null;
  }

  /// Trims and strips control / bidi-override characters that can be used to
  /// spoof text (e.g. reversed phone numbers in chat).
  static String clean(String? v) => (v ?? '').replaceAll(_control, '').trim();

  static bool isSafeId(String? id) => id != null && _id.hasMatch(id);

  static final digitsOnly = FilteringTextInputFormatter.digitsOnly;
  static TextInputFormatter maxLen(int n) => LengthLimitingTextInputFormatter(n);
}
