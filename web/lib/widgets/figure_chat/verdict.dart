import 'package:flutter/painting.dart';

import '../ai/jeff_rich.dart';

/// A reply laid out the way the figure chat screen draws it.
///
/// Jeff's prompt has him open on the verdict ("first five words carry the
/// answer"), so the first sentence of the first prose segment becomes the
/// headline and is drawn on the figure. [figure] is the first ub:figure in the
/// reply, wherever it sits. [rest] is everything else in order: the remainder
/// of that first paragraph, further prose, charts and tables.
class FigureReply {
  const FigureReply({this.verdict, this.figure, this.rest = const []});

  final String? verdict;
  final JeffFigureSpec? figure;
  final List<JeffSegment> rest;
}

// A sentence ends at . ! or ? followed by whitespace or the end of the text, so
// "$4.49" and "3.5%" never end one.
final RegExp _sentenceEnd = RegExp(r'[.!?](?=\s|$)');

/// The longest headline worth drawing large. A first sentence longer than this
/// is a paragraph, and it reads better as one.
const int kMaxVerdictLength = 110;

/// Split [text] into its first sentence and the rest.
///
/// Looks only at the first line, because Jeff breaks lines for timing and a
/// line break is always the end of the opening beat. Returns a null verdict
/// when that first sentence is too long to be a headline.
({String? verdict, String rest}) splitVerdict(String text) {
  final trimmed = text.trimLeft();
  if (trimmed.isEmpty) return (verdict: null, rest: '');
  final newline = trimmed.indexOf('\n');
  final firstLine = newline < 0 ? trimmed : trimmed.substring(0, newline);
  final match = _sentenceEnd.firstMatch(firstLine);
  final cut = match == null ? firstLine.length : match.end;
  final verdict = firstLine.substring(0, cut).trim();
  if (verdict.isEmpty || verdict.length > kMaxVerdictLength) {
    return (verdict: null, rest: trimmed);
  }
  return (verdict: _stripBold(verdict), rest: trimmed.substring(cut).trim());
}

String _stripBold(String s) => s.replaceAll('**', '');

/// Lay out a whole reply (possibly still streaming) for the figure screen.
FigureReply layoutReply(String message) {
  final segments = parseJeffMessage(message);
  String? verdict;
  JeffFigureSpec? figure;
  final rest = <JeffSegment>[];

  for (final (i, seg) in segments.indexed) {
    if (i == 0 && seg is JeffProse) {
      final split = splitVerdict(seg.text);
      verdict = split.verdict;
      if (split.rest.isNotEmpty) rest.add(JeffProse(split.rest));
      continue;
    }
    if (figure == null && seg is JeffFigureSpec) {
      figure = seg;
      continue;
    }
    rest.add(seg);
  }
  return FigureReply(verdict: verdict, figure: figure, rest: rest);
}

/// `**bold**` spans as TextSpans. Jeff's long register bolds the numbers that
/// matter; anything else in the text is literal.
List<TextSpan> boldSpans(String text, TextStyle base, TextStyle bold) {
  final parts = text.split('**');
  return [
    for (final (i, part) in parts.indexed)
      if (part.isNotEmpty) TextSpan(text: part, style: i.isOdd ? bold : base),
  ];
}
