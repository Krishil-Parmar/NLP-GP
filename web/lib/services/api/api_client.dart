// Demo HTTP client for the standalone Jeff web app.
//
// Same public surface as Velm's `ApiClient` (getJson / postJson / request /
// postSse + `apiClientProvider`), so the repositories copied from Velm compile
// unchanged. What is gone is everything that exists for production:
//
//   * Supabase bearer tokens, refresh-on-401 and sign-out. The demo server
//     serves one fixed user and has no login.
//   * The `x-amz-content-sha256` body hash CloudFront's OAC requires on
//     Jeff's Function URL (ADR 021 §5). There is no CloudFront locally.
//   * TLS pinning (native only).
//
// One thing is different on purpose: `postSse` uses the browser's `fetch()` and
// reads the body as a `ReadableStream`. Velm's version goes through Dio, whose
// web adapter is XMLHttpRequest with `responseType = 'arraybuffer'`, which only
// hands the body over once the request completes. On web that turns a streamed
// answer into one that appears all at once at the end. Reading the fetch body
// stream delivers each SSE frame the moment it arrives.

import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:web/web.dart' as web;

import 'api_config.dart';
import 'api_exception.dart';
import 'json.dart';

class ApiClient {
  ApiClient({Dio? dio, String? baseUrl})
      : _baseUrl = baseUrl ?? ApiConfig.baseUrl,
        _dio = dio ??
            Dio(
              BaseOptions(
                baseUrl: baseUrl ?? ApiConfig.baseUrl,
                connectTimeout: ApiConfig.connectTimeout,
                receiveTimeout: ApiConfig.receiveTimeout,
                headers: {'Content-Type': 'application/json'},
                validateStatus: (s) => s != null && s >= 200 && s < 300,
              ),
            );

  final String _baseUrl;
  final Dio _dio;

  Future<JsonMap> getJson(String path, {Map<String, dynamic>? query}) async {
    return _unwrapObject(() => _dio.get<dynamic>(path, queryParameters: query));
  }

  Future<JsonMap> postJson(String path, {Object? body}) async {
    return _unwrapObject(() => _dio.post<dynamic>(path, data: body));
  }

  Future<JsonMap> putJson(String path, {Object? body}) async {
    return _unwrapObject(() => _dio.put<dynamic>(path, data: body));
  }

  Future<JsonMap> deleteJson(String path, {Object? body}) async {
    return _unwrapObject(() => _dio.delete<dynamic>(path, data: body));
  }

  /// POST that answers with server-sent events. Yields one record per frame,
  /// as it arrives.
  Stream<({String event, String data})> postSse(
    String path, {
    Object? body,
  }) async* {
    final abort = web.AbortController();
    final web.Response res;
    try {
      res = await web.window
          .fetch(
            '$_baseUrl$path'.toJS,
            web.RequestInit(
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
                'Accept': 'text/event-stream',
              }.jsify()! as JSObject,
              body: jsonEncode(body ?? const <String, dynamic>{}).toJS,
              signal: abort.signal,
            ),
          )
          .toDart;
    } catch (e) {
      throw ApiException(
        statusCode: null,
        error: 'network_error',
        message: 'Could not reach the Jeff server at $_baseUrl ($e)',
      );
    }

    if (!res.ok) {
      throw _envelopeToException(res.status, (await res.text().toDart).toDart);
    }
    final reader = res.body!.getReader() as web.ReadableStreamDefaultReader;

    String? event;
    String? data;
    try {
      final lines = _chunks(reader)
          .transform(const Utf8Decoder(allowMalformed: true))
          .transform(const LineSplitter());
      await for (final line in lines) {
        if (line.isEmpty) {
          if (data != null) yield (event: event ?? 'message', data: data);
          event = null;
          data = null;
        } else if (line.startsWith('event:')) {
          event = line.substring(6).trim();
        } else if (line.startsWith('data:')) {
          final value = line.substring(5).trim();
          data = data == null ? value : '$data\n$value';
        }
      }
    } finally {
      // Runs on normal completion and when the listener cancels mid-answer
      // (new chat, Stop): abort so the server sees the disconnect.
      abort.abort();
    }
  }

  static Stream<List<int>> _chunks(web.ReadableStreamDefaultReader reader) async* {
    while (true) {
      final result = await reader.read().toDart;
      if (result.done) return;
      final value = result.value;
      if (value == null) continue;
      yield (value as JSUint8Array).toDart;
    }
  }

  Future<dynamic> request(
    String method,
    String path, {
    Map<String, dynamic>? query,
    Object? body,
  }) async {
    try {
      final res = await _dio.request<dynamic>(
        path,
        queryParameters: query,
        data: body,
        options: Options(method: method),
      );
      return res.data;
    } on DioException catch (e) {
      throw _toApiException(e);
    }
  }

  Future<JsonMap> _unwrapObject(
    Future<Response<dynamic>> Function() send,
  ) async {
    try {
      final res = await send();
      final data = res.data;
      if (data is JsonMap) return data;
      if (data is Map) return Map<String, dynamic>.from(data);
      return <String, dynamic>{};
    } on DioException catch (e) {
      throw _toApiException(e);
    }
  }

  ApiException _envelopeToException(int status, String text) {
    try {
      final decoded = jsonDecode(text);
      if (decoded is Map) {
        return ApiException(
          statusCode: status,
          error: asString(decoded['error']).isEmpty ? 'error' : asString(decoded['error']),
          message: asString(decoded['message']).isEmpty
              ? 'Request failed'
              : asString(decoded['message']),
        );
      }
    } on FormatException {
      // Not JSON; fall through.
    }
    return ApiException(statusCode: status, error: 'error', message: 'Request failed ($status)');
  }

  ApiException _toApiException(DioException e) {
    final res = e.response;
    final status = res?.statusCode;
    final data = res?.data;
    if (data is Map) {
      final env = Map<String, dynamic>.from(data);
      return ApiException(
        statusCode: status,
        error: asString(env['error']).isEmpty ? 'error' : asString(env['error']),
        message: asString(env['message']).isEmpty
            ? (e.message ?? 'Request failed')
            : asString(env['message']),
        requestId: env['request_id']?.toString(),
      );
    }
    return ApiException(
      statusCode: status,
      error: status == null ? 'network_error' : 'error',
      message: e.message ?? 'Network error',
    );
  }
}

final apiClientProvider = Provider<ApiClient>((ref) => ApiClient());
