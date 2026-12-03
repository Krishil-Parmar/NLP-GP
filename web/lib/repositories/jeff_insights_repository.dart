import '../models/jeff_insight.dart';
import '../services/api/api_client.dart';

/// Jeff's proactive insight cards — pending cards from the backend feed
/// (`GET /api/v1/jeff/insights`, score-ranked) and the card actions that
/// feed the engagement loop (`POST /api/v1/jeff/insights/{id}/status`).
abstract interface class JeffInsightsRepository {
  Future<List<JeffInsight>> pending();
  Future<void> setStatus(String insightId, String status);
}

class ApiJeffInsightsRepository implements JeffInsightsRepository {
  ApiJeffInsightsRepository(this._api);

  final ApiClient _api;

  @override
  Future<List<JeffInsight>> pending() async {
    final json = await _api.getJson('/api/v1/jeff/insights');
    final items = (json['insights'] as List<dynamic>? ?? const []);
    return items
        .whereType<Map>()
        .map((m) => JeffInsight.fromJson(Map<String, dynamic>.from(m)))
        .toList();
  }

  @override
  Future<void> setStatus(String insightId, String status) async {
    await _api.postJson(
      '/api/v1/jeff/insights/$insightId/status',
      body: {'status': status},
    );
  }
}
