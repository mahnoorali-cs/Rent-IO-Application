import 'package:flutter/foundation.dart';

/// Debug-only logger. In release builds nothing is printed, so no tokens,
/// phone numbers or server responses can leak into device logs.
class Log {
  Log._();

  static void d(String message) {
    if (kDebugMode) debugPrint('[rentio] $message');
  }

  static void e(String message, [Object? error]) {
    if (kDebugMode) debugPrint('[rentio][error] $message ${error ?? ''}');
  }
}
