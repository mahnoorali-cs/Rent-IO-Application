import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:dio/dio.dart';
import 'package:dio/io.dart';

import '../config/env.dart';
import '../security/token_store.dart';
import '../utils/log.dart';
import 'api_exception.dart';

/// HTTPS client for the Django REST API.
///  * HTTPS only (plain HTTP only to a local dev server in debug builds),
///    certificate pinning (CERT_PINS), short timeouts.
///  * Bearer token from secure storage; one refresh at a time (queued
///    interceptor), then the original request is retried once.
///  * On a failed refresh the session is wiped and [onSessionExpired] fires.
class ApiClient {
  ApiClient({required this.tokens, required this.onSessionExpired}) {
    _dio = _build()..interceptors.add(QueuedInterceptorsWrapper(onRequest: _onRequest, onError: _onError));
    // Separate client without interceptors for token refresh and the single
    // retry: calling the queued client from inside its own error handler
    // would wait on itself.
    _raw = _build();
  }

  final TokenStore tokens;
  final void Function() onSessionExpired;
  late final Dio _dio;
  late final Dio _raw;

  static const _noAuth = {'/auth/signup/', '/auth/otp/send/', '/auth/otp/verify/', '/auth/token/refresh/'};

  Dio _build() {
    final dio = Dio(
      BaseOptions(
        baseUrl: Env.apiBaseUrl,
        connectTimeout: const Duration(seconds: 15),
        receiveTimeout: const Duration(seconds: 30),
        sendTimeout: const Duration(seconds: 60),
        responseType: ResponseType.json,
        headers: {'Accept': 'application/json', 'X-Client': 'rentio-mobile'},
        followRedirects: false,
        validateStatus: (s) => s != null && s >= 200 && s < 300,
      ),
    );
    final pins = Env.certPins;
    final adapter = dio.httpClientAdapter as IOHttpClientAdapter;
    adapter.createHttpClient = () {
      final client = HttpClient()..badCertificateCallback = (cert, host, port) => false;
      client.idleTimeout = const Duration(seconds: 15);
      return client;
    };
    if (pins.isNotEmpty) {
      adapter.validateCertificate = (cert, host, port) {
        if (cert == null) return false;
        return pins.contains(sha256.convert(cert.der).toString());
      };
    }
    return dio;
  }

  Future<void> _onRequest(RequestOptions o, RequestInterceptorHandler h) async {
    if (!Env.isAllowedTransport(o.uri)) {
      return h.reject(DioException(requestOptions: o, message: 'Blocked insecure request'));
    }
    if (!_noAuth.contains(o.path)) {
      final token = await tokens.access();
      if (token != null) o.headers['Authorization'] = 'Bearer $token';
    }
    h.next(o);
  }

  Future<void> _onError(DioException e, ErrorInterceptorHandler h) async {
    final req = e.requestOptions;
    final isAuthCall = _noAuth.contains(req.path);
    if (e.response?.statusCode != 401 || isAuthCall || req.extra['retried'] == true) {
      return h.next(e);
    }
    // Another queued request may have refreshed the token already.
    final current = await tokens.access();
    final alreadyRefreshed = current != null && req.headers['Authorization'] != 'Bearer $current';
    final ok = alreadyRefreshed || await _refresh();
    if (!ok) {
      await tokens.clear();
      onSessionExpired();
      return h.next(e);
    }
    try {
      final token = await tokens.access();
      req.headers['Authorization'] = 'Bearer $token';
      req.extra['retried'] = true;
      final res = await _raw.fetch<dynamic>(req);
      h.resolve(res);
    } on DioException catch (err) {
      h.next(err);
    }
  }

  Future<bool> _refresh() async {
    final refresh = await tokens.refresh();
    if (refresh == null) return false;
    try {
      final res = await _raw.post<Map<String, dynamic>>('/auth/token/refresh/', data: {'refresh': refresh});
      final d = res.data!;
      await tokens.save(access: d['access'] as String, refresh: (d['refresh'] as String?) ?? refresh);
      return true;
    } catch (err) {
      Log.e('token refresh failed');
      return false;
    }
  }

  Future<T> get<T>(String path, {Map<String, dynamic>? query}) =>
      _call(() => _dio.get<T>(path, queryParameters: query));

  Future<T> post<T>(String path, {Object? data, String? idempotencyKey}) => _call(
        () => _dio.post<T>(path, data: data, options: _opts(idempotencyKey)),
      );

  Future<T> put<T>(String path, {Object? data}) => _call(() => _dio.put<T>(path, data: data));

  Future<T> patch<T>(String path, {Object? data}) => _call(() => _dio.patch<T>(path, data: data));

  Future<T> delete<T>(String path) => _call(() => _dio.delete<T>(path));

  Options? _opts(String? key) => key == null ? null : Options(headers: {'Idempotency-Key': key});

  Future<T> _call<T>(Future<Response<T>> Function() run) async {
    try {
      final res = await run();
      return res.data as T;
    } catch (e) {
      throw ApiException.from(e);
    }
  }
}
