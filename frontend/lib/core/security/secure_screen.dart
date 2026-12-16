import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

/// Blocks screenshots and screen recording (Android FLAG_SECURE) while a
/// sensitive screen is visible: OTP entry, payments, rent receipts.
/// Implemented natively in android/.../MainActivity.kt. iOS has no
/// equivalent, so the call is a safe no-op there.
class SecureScreen extends StatefulWidget {
  const SecureScreen({super.key, required this.child});
  final Widget child;

  static const _channel = MethodChannel('rentio/secure_screen');
  static int _depth = 0;

  static Future<void> _set(bool on) async {
    try {
      await _channel.invokeMethod<void>(on ? 'enable' : 'disable');
    } on MissingPluginException {
      // iOS / tests.
    } on PlatformException {
      // Never crash the UI because of this.
    }
  }

  @override
  State<SecureScreen> createState() => _SecureScreenState();
}

class _SecureScreenState extends State<SecureScreen> {
  @override
  void initState() {
    super.initState();
    if (SecureScreen._depth++ == 0) SecureScreen._set(true);
  }

  @override
  void dispose() {
    if (--SecureScreen._depth == 0) SecureScreen._set(false);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
