/// A proactive Jeff insight card (backend `app.jeff_insights`, JEFF_OVERHAUL §7).
///
/// `payload` carries the structured facts with every number as an exact
/// 2-dp string — display them verbatim (money is display-only on the
/// client). `copyText` is Jeff-voice text once the server polish stage
/// writes it; until then [body] renders a deterministic template from the
/// payload so cards work either way.
library;

import '../services/api/json.dart';

class JeffInsight {
  JeffInsight({
    required this.id,
    required this.type,
    required this.payload,
    required this.copyText,
    required this.score,
    required this.status,
  });

  final String id;
  final String type;
  final Map<String, dynamic> payload;
  final String? copyText;
  final double score;
  final String status;

  factory JeffInsight.fromJson(Map<String, dynamic> json) {
    final rawPayload = json['payload'];
    return JeffInsight(
      id: asString(json['id']),
      type: asString(json['type']),
      payload: rawPayload is Map ? Map<String, dynamic>.from(rawPayload) : const {},
      copyText: json['copy_text'] == null ? null : asString(json['copy_text']),
      score: (json['score'] as num?)?.toDouble() ?? 0,
      status: asString(json['status']),
    );
  }

  /// Short badge label for the card header.
  String get title => switch (type) {
        'over' => 'Over budget',
        'breach_imminent' => 'Heads up',
        'sub_creep' => 'Price creep',
        'bill_ahead' => 'Bill soon',
        'dup_charge' => 'Double charge?',
        'sts_risk' => 'Running low',
        'anomaly' => 'Unusual charge',
        'win' => 'Win',
        _ => 'Heads up',
      };

  /// Card body: server-polished copy when present, else a deterministic
  /// template over the payload (numbers verbatim — never recomputed here).
  String get body {
    final copy = copyText;
    if (copy != null && copy.trim().isNotEmpty) return copy;
    switch (type) {
      case 'over':
        return '${_cat('cat')} is \$${_s('over_by')} over its \$${_s('b')} budget this month.';
      case 'breach_imminent':
        return '${_cat('cat')} is pacing to \$${_s('projected')} against a \$${_s('b')} budget.';
      case 'sub_creep':
        final oldPrice = _s('old');
        return oldPrice.isEmpty
            ? '${_s('merch')} changed price — now \$${_s('new')}.'
            : '${_s('merch')} went \$$oldPrice to \$${_s('new')} a month.';
      case 'bill_ahead':
        return '${_s('name')} (\$${_s('amt')}) is due ${_dueDay()}.';
      case 'dup_charge':
        return '${_s('merch')} charged \$${_s('amt')} twice within two days.';
      case 'win':
        return '${_cat('cat')} stayed under budget two months straight. Keep it rolling.';
      default:
        return 'Something worth a look in your money.';
    }
  }

  /// The message sent to Jeff when the card is tapped ("tell me more").
  String get chatPrompt => switch (type) {
        'over' => 'Why am I over budget on ${_cat('cat')}?',
        'breach_imminent' => 'Am I going to blow my ${_cat('cat')} budget?',
        'sub_creep' => 'Tell me about the ${_s('merch')} price increase',
        'bill_ahead' => 'Tell me about my upcoming ${_s('name')} bill',
        'dup_charge' => 'Was I double charged by ${_s('merch')}?',
        'win' => 'How am I doing on ${_cat('cat')}?',
        _ => 'Tell me more about this: $body',
      };

  String _s(String key) => asString(payload[key]);

  /// GROCERIES / EATING_OUT → "groceries" / "eating out".
  String _cat(String key) => _s(key).toLowerCase().replaceAll('_', ' ');

  String _dueDay() {
    final due = parseTimestamp(_s('due'));
    if (due == null) return 'soon';
    const months = [
      'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
      'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
    ];
    return '${due.day} ${months[due.month - 1]}';
  }
}
