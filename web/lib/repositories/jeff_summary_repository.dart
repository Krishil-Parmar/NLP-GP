import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../services/api/api_client.dart';
import '../services/api/json.dart';

/// Which Jeff is answering: the real model, the scripted demo, or none.
enum JeffMode { live, demo, off }

/// The chat header's figures (`GET /api/v1/jeff/summary`), read from the same
/// State Block Jeff answers from.
class JeffSummary {
  const JeffSummary({this.safeToSpend, this.nextPayDate, this.mode = JeffMode.live});

  final double? safeToSpend;
  final DateTime? nextPayDate;
  final JeffMode mode;

  factory JeffSummary.fromJson(JsonMap json) => JeffSummary(
        safeToSpend:
            json['safe_to_spend'] == null ? null : parseMoney(json['safe_to_spend']),
        nextPayDate: parseTimestamp(json['next_pay_date']),
        mode: switch (json['jeff_mode']) {
          'demo' => JeffMode.demo,
          'off' => JeffMode.off,
          _ => JeffMode.live,
        },
      );
}

/// The header is an extra: a failed fetch shows no figures, never an error.
final jeffSummaryProvider = FutureProvider<JeffSummary?>((ref) async {
  try {
    final json = await ref.watch(apiClientProvider).getJson('/api/v1/jeff/summary');
    return JeffSummary.fromJson(json);
  } catch (_) {
    return null;
  }
});
