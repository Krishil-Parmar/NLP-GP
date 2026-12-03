/// Backend base URL — the single ingress (CloudFront → WAF → API Gateway →
/// services/backend). Injected at build time per environment:
///
///   flutter run --dart-define=API_BASE_URL=https://YOUR_CLOUDFRONT_DOMAIN
///
/// Default targets a local backend for dev. On the Android emulator use
/// `http://10.0.2.2:8000`; the iOS simulator can use `http://localhost:8000`.
class ApiConfig {
  const ApiConfig._();

  static const String baseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://localhost:8000',
  );

  static const Duration connectTimeout = Duration(seconds: 10);
  static const Duration receiveTimeout = Duration(seconds: 20);
}
