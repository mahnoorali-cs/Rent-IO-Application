import 'package:dio/dio.dart';

/// One error type for the whole app. Messages are safe to show to users:
/// raw server responses and stack traces are never displayed.
///
/// The Django API answers every error as
///   {"error": {"code": "...", "message": "...", "fields": {"name": ["..."]}, "retry_after_seconds": 30}}
class ApiException implements Exception {
  ApiException(this.message, {this.statusCode, this.code, this.fieldErrors = const {}, this.retryAfter});

  final String message;
  final int? statusCode;

  /// Machine-readable reason from the API, e.g. `invalid_code`, `already_submitted`.
  final String? code;
  final Map<String, String> fieldErrors;
  final Duration? retryAfter;

  bool get isUnauthorized => statusCode == 401;
  bool get isRateLimited => statusCode == 429;
  bool get isNotFound => statusCode == 404;
  bool get isConflict => statusCode == 409;

  @override
  String toString() => message;

  static const _maxLen = 200;

  factory ApiException.from(Object error) {
    if (error is ApiException) return error;
    if (error is DioException) {
      switch (error.type) {
        case DioExceptionType.connectionTimeout:
        case DioExceptionType.sendTimeout:
        case DioExceptionType.receiveTimeout:
          return ApiException('The connection timed out. Please try again.');
        case DioExceptionType.connectionError:
          return ApiException('No internet connection.');
        case DioExceptionType.badCertificate:
          return ApiException('Secure connection could not be verified.');
        case DioExceptionType.cancel:
          return ApiException('Request cancelled.');
        default:
          break;
      }
      final status = error.response?.statusCode;
      final data = error.response?.data;
      final body = data is Map && data['error'] is Map ? data['error'] as Map : null;

      String? message;
      String? code;
      Duration? retry;
      final fields = <String, String>{};
      if (body != null) {
        message = _short(body['message']);
        code = body['code'] is String ? body['code'] as String : null;
        final s = body['retry_after_seconds'];
        if (s is num) retry = Duration(seconds: s.toInt());
        final f = body['fields'];
        if (f is Map) f.forEach((k, v) => _addField(fields, k, v));
      } else if (data is Map) {
        // Fallback: plain DRF format {"detail": "...", "field": ["..."]}.
        message = _short(data['detail']);
        data.forEach((k, v) {
          if (k != 'detail') _addField(fields, k, v);
        });
      }
      // A single field error reads better than the generic message.
      if (fields.length == 1 && (message == null || message == fields.values.first)) {
        message = fields.values.first;
      }
      return ApiException(message ?? _byStatus(status), statusCode: status, code: code, fieldErrors: fields, retryAfter: retry);
    }
    return ApiException('Something went wrong. Please try again.');
  }

  static String? _short(Object? v) => v is String && v.isNotEmpty && v.length <= _maxLen ? v : null;

  static void _addField(Map<String, String> out, Object? key, Object? value) {
    if (key is! String) return;
    final first = value is List && value.isNotEmpty ? value.first : value;
    final text = _short(first);
    if (text != null) out[key] = text;
  }

  static String _byStatus(int? code) => switch (code) {
        400 => 'Please check the details and try again.',
        401 => 'Your session has ended. Please log in again.',
        403 => 'You are not allowed to do this.',
        404 => 'Not found. It may have been removed.',
        409 => 'This was already done.',
        413 => 'The file is too large.',
        415 => 'This file type is not supported.',
        429 => 'Too many attempts. Please wait and try again.',
        _ => 'Something went wrong. Please try again.',
      };
}
