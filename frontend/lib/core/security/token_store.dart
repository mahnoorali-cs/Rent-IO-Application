import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Tokens live in the Android Keystore / iOS Keychain, never in
/// SharedPreferences, files or logs. The access token is also cached in
/// memory so it is not read from disk on every request.
class TokenStore {
  TokenStore([FlutterSecureStorage? storage])
      : _storage = storage ??
            const FlutterSecureStorage(
              aOptions: AndroidOptions(encryptedSharedPreferences: true, resetOnError: true),
              iOptions: IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device),
            );

  final FlutterSecureStorage _storage;
  static const _kAccess = 'rio_access';
  static const _kRefresh = 'rio_refresh';

  String? _access;

  Future<String?> access() async => _access ??= await _safeRead(_kAccess);
  Future<String?> refresh() => _safeRead(_kRefresh);

  Future<void> save({required String access, required String refresh}) async {
    _access = access;
    await _storage.write(key: _kAccess, value: access);
    await _storage.write(key: _kRefresh, value: refresh);
  }

  Future<void> clear() async {
    _access = null;
    await _storage.delete(key: _kAccess);
    await _storage.delete(key: _kRefresh);
  }

  Future<String?> _safeRead(String key) async {
    try {
      return await _storage.read(key: key);
    } catch (_) {
      // Corrupted keystore entry (e.g. after OS restore): force re-login.
      await _storage.deleteAll();
      return null;
    }
  }
}
