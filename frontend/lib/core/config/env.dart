import 'package:flutter/foundation.dart';

/// Build-time configuration, injected with `--dart-define`. Nothing secret
/// lives here: API keys and payment secrets stay on the server.
///
/// Production:
///   flutter run --release --dart-define=USE_MOCK=false \
///     --dart-define=API_BASE_URL=https://api.rentio.pk/api/v1 \
///     --dart-define=CERT_PINS=<sha256-hex>,<backup-sha256-hex>
///
/// Local Django on your PC (Android emulator):
///   flutter run --dart-define=USE_MOCK=false \
///     --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
class Env {
  Env._();

  static const bool useMock = bool.fromEnvironment('USE_MOCK', defaultValue: true);

  static const String apiBaseUrl =
      String.fromEnvironment('API_BASE_URL', defaultValue: 'https://192.168.100.112:8000/api/v1');

  /// Comma-separated SHA-256 fingerprints (hex) of the server certificate and a
  /// backup. Empty disables pinning (only acceptable for local development).
  static const String _certPins = String.fromEnvironment('CERT_PINS');

  /// Hosts the app may open for hosted payment checkout pages.
  static const String _paymentHosts =
      String.fromEnvironment('PAYMENT_HOSTS', defaultValue: 'checkout.rentio.pk');

  static List<String> get certPins =>
      _certPins.split(',').map((e) => e.trim().toLowerCase()).where((e) => e.isNotEmpty).toList();

  static Set<String> get paymentHosts =>
      _paymentHosts.split(',').map((e) => e.trim().toLowerCase()).where((e) => e.isNotEmpty).toSet();

  static final Uri _api = Uri.parse(apiBaseUrl);

  /// Scheme + host + port of the API, used to resolve relative media URLs.
  static Uri get apiOrigin => Uri(scheme: _api.scheme, host: _api.host, port: _api.hasPort ? _api.port : null);

  /// Plain HTTP is accepted only in debug builds and only for a development
  /// machine: the emulator alias, localhost or a private LAN address.
  /// Release builds always require HTTPS.
  static bool isLocalDevHost(String host) {
    if (!kDebugMode) return false;
    final h = host.toLowerCase();
    if (h == 'localhost' || h == '127.0.0.1' || h == '10.0.2.2' || h == '10.0.3.2') return true;
    final p = h.split('.').map(int.tryParse).toList();
    if (p.length != 4 || p.any((x) => x == null)) return false;
    final a = p[0]!, b = p[1]!;
    return (a == 192 && b == 168) || a == 10 || (a == 172 && b >= 16 && b <= 31);
  }

  /// True when a request to [uri] may be sent: HTTPS, or HTTP to a local
  /// development server in a debug build.
  static bool isAllowedTransport(Uri uri) =>
      uri.scheme == 'https' || (uri.scheme == 'http' && isLocalDevHost(uri.host));

  /// Hosted payment pages: an allow-listed HTTPS host, or (debug only) the
  /// local server's test gateway page.
  static bool isAllowedCheckout(Uri url) {
    final host = url.host.toLowerCase();
    if (url.scheme == 'https' && paymentHosts.contains(host)) return true;
    return url.scheme == 'http' && isLocalDevHost(host) && host == _api.host.toLowerCase();
  }

  /// Refuse to start against an insecure API. Called once from main().
  static void assertSecure() {
    if (useMock) return;
    if (_api.host.isEmpty || !isAllowedTransport(_api)) {
      throw StateError('API_BASE_URL must be a valid https:// URL (http:// is allowed only for a local server in debug builds)');
    }
  }
}
