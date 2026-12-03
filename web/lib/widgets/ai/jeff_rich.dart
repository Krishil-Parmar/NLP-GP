import 'dart:convert';

/// Parsing for Jeff's rich replies.
///
/// Jeff answers in short prose, but on data-heavy asks ("what did last month
/// look like?", "am I improving on food?") the backend prompt has him emit a
/// fenced directive interleaved with that prose:
///
/// ```ub:table
/// {"title":"June","columns":["Category","Spent"],
///  "rows":[["Groceries","$3,075.68"],["Eating out","$226.78"]]}
/// ```
///
/// ```ub:chart
/// {"type":"bar","title":"Where June went",
///  "data":[{"label":"Groceries","value":3075.68},{"label":"Eating out","value":226.78}]}
/// ```
///
/// [parseJeffMessage] splits a reply into ordered [JeffSegment]s. Parsing is
/// deliberately forgiving: a malformed block is dropped rather than rendered as
/// raw JSON, and a reply with no fences is a single prose segment.

sealed class JeffSegment {
  const JeffSegment();
}

class JeffProse extends JeffSegment {
  const JeffProse(this.text);
  final String text;
}

class JeffTableSpec extends JeffSegment {
  const JeffTableSpec({this.title, required this.columns, required this.rows});
  final String? title;
  final List<String> columns; // 2 headers: [label, value]
  final List<List<String>> rows; // each row: [label, value] (value preformatted)
}

class JeffChartSpec extends JeffSegment {
  const JeffChartSpec({required this.isLine, this.title, required this.data});
  final bool isLine; // true → line (trend), false → bar (breakdown)
  final String? title;
  final List<JeffChartPoint> data;
}

class JeffChartPoint {
  const JeffChartPoint(this.label, this.value);
  final String label;
  final double value; // raw magnitude for scaling; the axis formats it
}

/// A figure drawn for one particular question (a ```ub:figure block).
///
/// Charts and tables are generic: a breakdown or a trend of anything. A figure
/// is the picture of one question shape, and the chat screen draws Jeff's
/// verdict straight onto it, so each kind carries exactly what its question
/// needs and nothing else. A malformed or incomplete figure is dropped, the
/// same as a malformed chart.
sealed class JeffFigureSpec extends JeffSegment {
  const JeffFigureSpec({this.title});
  final String? title;
}

/// "Why am I over on X": the cap and the transactions that make up the spend.
class JeffBudgetFigure extends JeffFigureSpec {
  const JeffBudgetFigure({super.title, required this.cap, required this.items});
  final double cap;
  final List<JeffChartPoint> items; // biggest first

  double get total => items.fold(0, (sum, i) => sum + i.value);
}

/// "When will I reach X": saved against target, on a month timeline.
class JeffGoalFigure extends JeffFigureSpec {
  const JeffGoalFigure({
    super.title,
    required this.saved,
    required this.target,
    required this.start,
    this.eta,
    this.deadline,
  });
  final double saved;
  final double target;
  final DateTime start; // first of a month
  final DateTime? eta; // first of a month
  final DateTime? deadline; // first of a month
}

/// "What's coming out": bills on their days, from today to an end date.
class JeffScheduleFigure extends JeffFigureSpec {
  const JeffScheduleFigure({
    super.title,
    required this.start,
    required this.end,
    this.endLabel,
    required this.items,
  });
  final DateTime start;
  final DateTime end;
  final String? endLabel;
  final List<JeffScheduleItem> items;

  double get total => items.fold(0, (sum, i) => sum + i.value);
}

class JeffScheduleItem {
  const JeffScheduleItem(this.date, this.label, this.value);
  final DateTime date;
  final String label;
  final double value;
}

/// "Did X go up": one thing, before and after.
class JeffChangeFigure extends JeffFigureSpec {
  const JeffChangeFigure({
    super.title,
    required this.before,
    required this.after,
    this.note,
  });
  final JeffChartPoint before;
  final JeffChartPoint after;
  final String? note;
}

/// Structured prose — the long register (ADR 021).
///
/// Jeff answers short questions in plain prose and always will. A planning
/// question is a different job: comparing two paths over three years wants
/// headings and bullets, and a wall of unbroken text is worse for the reader
/// than a little structure. So the prompt allows `##`, `-` and `**bold**` on
/// long answers only, and this carries them.
///
/// Only those three. Not a markdown renderer — an allow-list. Anything else
/// (links, images, raw HTML, code fences) is content from a language model
/// going onto a financial screen, and the ways that can go wrong all start with
/// "well, it also supports…".
class JeffMarkdown extends JeffSegment {
  const JeffMarkdown(this.blocks);
  final List<JeffMarkdownNode> blocks;
}

/// One line of structured prose.
class JeffMarkdownNode {
  const JeffMarkdownNode({required this.kind, required this.text});
  final JeffMarkdownKind kind;
  final String text;
}

enum JeffMarkdownKind { heading, bullet, paragraph }

// A heading (## or ###) or a bullet (- or *) at the start of a line. `#` alone
// is excluded: a single hash is more often "#1" than a title.
final RegExp _headingLine = RegExp(r'^#{2,3}\s+(.+)$');
final RegExp _bulletLine = RegExp(r'^[-*]\s+(.+)$');

/// True when [text] uses any of the three structures we render.
bool looksStructured(String text) {
  for (final line in text.split('\n')) {
    final trimmed = line.trimLeft();
    if (_headingLine.hasMatch(trimmed) || _bulletLine.hasMatch(trimmed)) {
      return true;
    }
  }
  return false;
}

/// Split prose into headings, bullets and paragraphs.
///
/// Consecutive plain lines are joined into one paragraph so a soft-wrapped
/// sentence does not render as several stacked Texts with a gap between each.
List<JeffMarkdownNode> parseStructure(String text) {
  final nodes = <JeffMarkdownNode>[];
  final paragraph = <String>[];

  void flush() {
    if (paragraph.isEmpty) return;
    nodes.add(JeffMarkdownNode(
      kind: JeffMarkdownKind.paragraph,
      text: paragraph.join(' ').trim(),
    ));
    paragraph.clear();
  }

  for (final raw in text.split('\n')) {
    final line = raw.trim();
    if (line.isEmpty) {
      flush();
      continue;
    }
    final heading = _headingLine.firstMatch(line);
    if (heading != null) {
      flush();
      nodes.add(JeffMarkdownNode(
        kind: JeffMarkdownKind.heading,
        text: heading.group(1)!.trim(),
      ));
      continue;
    }
    final bullet = _bulletLine.firstMatch(line);
    if (bullet != null) {
      flush();
      nodes.add(JeffMarkdownNode(
        kind: JeffMarkdownKind.bullet,
        text: bullet.group(1)!.trim(),
      ));
      continue;
    }
    paragraph.add(line);
  }
  flush();
  return nodes;
}

// Content between the opening ```ub:<kind> fence and the closing ```. Using a
// lazy [\s\S]*? (not \{.*?\}) so nested braces/arrays in the JSON are captured
// whole — chart `data` is an array of objects.
final RegExp _fence = RegExp(r'```ub:(table|chart|figure)[ \t]*\r?\n?([\s\S]*?)```');

// Stray triple-backtick fences that survive into prose (defensive).
final RegExp _looseFence = RegExp(r'```[a-zA-Z:]*');

// An opening ub: fence whose closing ``` has not arrived yet.
//
// Only ever the tail of a STREAMING message, and only because [_fence] needs
// both ends to match. Until the block closes, its half-written JSON is just
// text, so the reader watched `{"type":"bar","title":"Where it went","data":[{"l`
// crawl across the screen and then snap into a chart. One block made that a
// glitch. Jeff can now attach three, which would make it the whole answer.
final RegExp _openFence = RegExp(r'```ub:(?:table|chart|figure)');

List<JeffSegment> parseJeffMessage(String message) {
  final out = <JeffSegment>[];
  var cursor = 0;

  for (final m in _fence.allMatches(message)) {
    final before = message.substring(cursor, m.start);
    _addProse(out, before);
    cursor = m.end;

    final block = _tryBlock(m.group(1)!, m.group(2)!.trim());
    if (block != null) out.add(block);
  }
  // Every complete fence was consumed above, so a ub: opener left in the tail
  // has no closing ``` and is still being written. Drop it and everything
  // after: the block appears when it can be drawn, not before.
  var tail = message.substring(cursor);
  final unterminated = _openFence.firstMatch(tail);
  if (unterminated != null) tail = tail.substring(0, unterminated.start);
  _addProse(out, tail);

  if (out.isEmpty) {
    // A reply that is nothing but an opening fence is the first delta of a
    // chart, so there is nothing to show yet. Falling back to `message` here
    // would print the raw JSON this function just went to the trouble of
    // hiding.
    if (unterminated != null) return out;
    final cleaned = message.replaceAll(_fence, '').trim();
    out.add(JeffProse(cleaned.isEmpty ? message.trim() : cleaned));
  }
  return out;
}

void _addProse(List<JeffSegment> out, String raw) {
  final text = raw.replaceAll(_looseFence, '').trim();
  if (text.isEmpty) return;
  // Structured prose becomes a JeffMarkdown so the renderer can lay out
  // headings and bullets; everything else stays a plain JeffProse and renders
  // exactly as it always has. The short register is untouched by this.
  out.add(looksStructured(text) ? JeffMarkdown(parseStructure(text)) : JeffProse(text));
}

JeffSegment? _tryBlock(String kind, String raw) {
  try {
    final json = jsonDecode(raw) as Map<String, dynamic>;
    if (kind == 'figure') return _tryFigure(json);
    if (kind == 'table') {
      final columns = (json['columns'] as List?)
              ?.map((e) => e.toString())
              .toList() ??
          const [];
      final rows = (json['rows'] as List?)
              ?.map((r) => (r as List).map((e) => e.toString()).toList())
              .where((r) => r.length >= 2)
              .toList() ??
          const [];
      if (columns.length < 2 || rows.isEmpty) return null;
      return JeffTableSpec(
        title: (json['title'] as String?)?.trim(),
        columns: columns,
        rows: rows,
      );
    }
    // chart
    final data = (json['data'] as List?)
            ?.map((e) {
              final p = e as Map<String, dynamic>;
              final v = p['value'];
              final value =
                  v is num ? v.toDouble() : double.tryParse('$v') ?? 0.0;
              return JeffChartPoint((p['label'] ?? '').toString(), value);
            })
            .where((p) => p.label.isNotEmpty)
            .toList() ??
        const [];
    if (data.isEmpty) return null;
    return JeffChartSpec(
      isLine: (json['type'] as String?)?.toLowerCase() == 'line',
      title: (json['title'] as String?)?.trim(),
      data: data,
    );
  } catch (_) {
    return null; // malformed → dropped, never shown as raw JSON
  }
}

// The longest timeline and schedule a figure will draw. Past this the columns
// get too thin to read, and the question was not one of these shapes anyway.
const int _maxGoalMonths = 36;
const int _maxScheduleDays = 31;

double? _num(Object? v) => v is num ? v.toDouble() : double.tryParse('$v');

DateTime? _month(Object? v) {
  final m = RegExp(r'^(\d{4})-(\d{2})').firstMatch('${v ?? ''}');
  if (m == null) return null;
  final month = int.parse(m.group(2)!);
  if (month < 1 || month > 12) return null;
  return DateTime(int.parse(m.group(1)!), month);
}

DateTime? _day(Object? v) {
  final d = DateTime.tryParse('${v ?? ''}');
  return d == null ? null : DateTime(d.year, d.month, d.day);
}

JeffChartPoint? _point(Object? v) {
  if (v is! Map) return null;
  final value = _num(v['value']);
  final label = '${v['label'] ?? ''}'.trim();
  if (value == null || label.isEmpty) return null;
  return JeffChartPoint(label, value);
}

int _monthsBetween(DateTime a, DateTime b) =>
    (b.year - a.year) * 12 + b.month - a.month;

JeffFigureSpec? _tryFigure(Map<String, dynamic> json) {
  final title = (json['title'] as String?)?.trim();
  switch (json['kind']) {
    case 'budget':
      final cap = _num(json['cap']);
      final items = [
        for (final raw in (json['items'] as List? ?? const []))
          if (_point(raw) case final p? when p.value > 0) p,
      ]..sort((a, b) => b.value.compareTo(a.value));
      if (cap == null || cap <= 0 || items.isEmpty) return null;
      return JeffBudgetFigure(title: title, cap: cap, items: items);
    case 'goal':
      final saved = _num(json['saved']);
      final target = _num(json['target']);
      final start = _month(json['start']);
      if (saved == null || target == null || target <= 0 || start == null) {
        return null;
      }
      DateTime? inRange(DateTime? m) {
        if (m == null) return null;
        final gap = _monthsBetween(start, m);
        return gap >= 0 && gap <= _maxGoalMonths ? m : null;
      }
      return JeffGoalFigure(
        title: title,
        saved: saved,
        target: target,
        start: start,
        eta: inRange(_month(json['eta'])),
        deadline: inRange(_month(json['deadline'])),
      );
    case 'schedule':
      final start = _day(json['start']);
      final end = _day(json['end']);
      if (start == null || end == null) return null;
      final span = end.difference(start).inDays;
      if (span < 0 || span > _maxScheduleDays) return null;
      final items = <JeffScheduleItem>[];
      for (final raw in (json['items'] as List? ?? const [])) {
        if (raw is! Map) continue;
        final date = _day(raw['date']);
        final value = _num(raw['value']);
        final label = '${raw['label'] ?? ''}'.trim();
        if (date == null || value == null || label.isEmpty) continue;
        if (date.isBefore(start) || date.isAfter(end)) continue;
        items.add(JeffScheduleItem(date, label, value));
      }
      if (items.isEmpty) return null;
      final endLabel = (json['end_label'] as String?)?.trim();
      return JeffScheduleFigure(
        title: title,
        start: start,
        end: end,
        endLabel: endLabel == null || endLabel.isEmpty ? null : endLabel,
        items: items,
      );
    case 'change':
      final before = _point(json['before']);
      final after = _point(json['after']);
      if (before == null || after == null) return null;
      final note = (json['note'] as String?)?.trim();
      return JeffChangeFigure(
        title: title,
        before: before,
        after: after,
        note: note == null || note.isEmpty ? null : note,
      );
  }
  return null;
}
