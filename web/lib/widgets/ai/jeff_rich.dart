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
final RegExp _fence = RegExp(r'```ub:(table|chart)[ \t]*\r?\n?([\s\S]*?)```');

// Stray triple-backtick fences that survive into prose (defensive).
final RegExp _looseFence = RegExp(r'```[a-zA-Z:]*');

// An opening ub: fence whose closing ``` has not arrived yet.
//
// Only ever the tail of a STREAMING message, and only because [_fence] needs
// both ends to match. Until the block closes, its half-written JSON is just
// text, so the reader watched `{"type":"bar","title":"Where it went","data":[{"l`
// crawl across the screen and then snap into a chart. One block made that a
// glitch. Jeff can now attach three, which would make it the whole answer.
final RegExp _openFence = RegExp(r'```ub:(?:table|chart)');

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
