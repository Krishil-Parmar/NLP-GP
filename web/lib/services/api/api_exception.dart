/// A normalized backend error. The backend returns a JSON envelope
/// `{ "error": "<code>", "message": "<human>", "request_id": "<id>" }`
/// (see services/backend/app.py). [ApiClient] maps every failure onto this.
class ApiException implements Exception {
  const ApiException({
    required this.statusCode,
    required this.error,
    required this.message,
    this.requestId,
  });

  /// HTTP status (null for transport-level failures: timeout, no connection).
  final int? statusCode;

  /// Machine-readable code from the envelope, e.g. `unauthorized`,
  /// `not_found`, `bad_request`, `upstream_*`. `network_error` for transport.
  final String error;

  /// Human-readable message.
  final String message;

  /// Correlates with backend logs.
  final String? requestId;

  bool get isUnauthorized => statusCode == 401 || error == 'unauthorized';
  bool get isNotFound => statusCode == 404 || error == 'not_found';
  bool get isNetwork => statusCode == null;

  @override
  String toString() =>
      'ApiException(${statusCode ?? "—"} $error): $message'
      '${requestId != null ? " [req=$requestId]" : ""}';
}
