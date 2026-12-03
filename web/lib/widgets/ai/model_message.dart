import 'package:flutter/material.dart';
import 'package:flutter_animate/flutter_animate.dart';
import 'package:rive/rive.dart' hide LinearGradient, RadialGradient;
import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';
import 'jeff_markdown.dart';
import 'jeff_rich.dart';
import 'jeff_table.dart';
import 'jeff_chart.dart';

/// Strip markdown emphasis so raw `*`/`**`/`_` markers never render as literal
/// characters in Jeff's plain-text replies (the model sometimes reaches for
/// `*word*`). Rich blocks (tables/charts) are handled separately, not here.
String _stripEmphasis(String s) => s
    .replaceAllMapped(RegExp(r'\*\*(.+?)\*\*'), (m) => m[1]!)
    .replaceAllMapped(RegExp(r'\*(.+?)\*'), (m) => m[1]!)
    .replaceAllMapped(RegExp(r'__(.+?)__'), (m) => m[1]!)
    .replaceAllMapped(RegExp(r'(?<![\w])_(.+?)_(?![\w])'), (m) => m[1]!);

class ModelMessage extends StatelessWidget {
  const ModelMessage({
    super.key,
    required this.text,
    this.isWelcome = false,
    this.messageId = '',
    this.streamingText,
    this.toolLabel,
  });

  final String text;
  final bool isWelcome;
  final String messageId;

  /// Set on the ONE message currently being streamed (ADR 021).
  ///
  /// A notifier rather than a rebuilt `text`: a 2,000-token answer arrives as
  /// 2,000 deltas, and calling `setState` on each would rebuild the whole
  /// message list 2,000 times. This way each delta repaints one Text.
  final ValueNotifier<String>? streamingText;

  /// What Jeff is doing while the stream is quiet — "Checking your
  /// transactions…". A tool call takes seconds, and silence reads as a hang.
  final ValueNotifier<String?>? toolLabel;

  static const _thinkingWords = [
    'Pondering',
    'Ruminating',
    'Cogitating',
    'Marinating',
    'Percolating',
    'Noodling',
    'Simmering',
    'Hallucinating',
    'Overthinking',
    'Caffeinating',
    'Brainstorming',
    'Yapping',
  ];

  // Deterministic per message — different word each message, stable across rebuilds
  String get _thinkingLabel =>
      _thinkingWords[messageId.hashCode.abs() % _thinkingWords.length];

  @override
  Widget build(BuildContext context) {
    final colors = context.velmColors;

    // Live turn: follow the notifier. Until the first token lands this shows
    // the same thinking placeholder as before, so the transition from "waiting"
    // to "answering" is the text appearing rather than a widget swap.
    final live = streamingText;
    if (live != null) {
      return ValueListenableBuilder<String>(
        valueListenable: live,
        builder: (context, streamed, _) {
          if (streamed.isEmpty) return _thinking(context, colors);
          return _prose(context, colors, streamed);
        },
      );
    }

    // Thinking placeholder — word + Rive hand loader beside it.
    if (text.isEmpty) {
      return _thinking(context, colors);
    }
    if (isWelcome) return _welcome(colors);
    return _prose(context, colors, text);
  }

  Widget _thinking(BuildContext context, AppColorScheme colors) {
    {
      final isDark = Theme.of(context).brightness == Brightness.dark;
      return Padding(
        padding: const EdgeInsets.only(top: 16, bottom: 16),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            Text(
              _thinkingLabel,
              style: AppTypography.hero28.copyWith(
                fontWeight: FontWeight.w700,
                color: colors.textPrimary.withValues(alpha: 0.5),
                height: 1.05,
                letterSpacing: -0.5,
              ),
            ),
            const SizedBox(width: 2),
            // Chroma-key: map pure black → transparent while leaving the
            // hand (light-coloured strokes) fully opaque. Works without
            // touching the Rive file internals.
            // Transform.translate nudges the hand up without affecting
            // layout — change the `dy` below to reposition vertically.
            Transform.translate(
              offset: const Offset(0, -5),
              child: ColorFiltered(
                // First three rows scale RGB — lower values = darker hand.
                // Fourth row is the chroma-key alpha calc (keep untouched).
                // Light mode uses 0.55 so the hand reads against the
                // green background without looking washed out.
                colorFilter:
                    isDark
                        ? const ColorFilter.matrix([
                          1,
                          0,
                          0,
                          0,
                          0,
                          0,
                          1,
                          0,
                          0,
                          0,
                          0,
                          0,
                          1,
                          0,
                          0,
                          1,
                          1,
                          1,
                          0,
                          -250,
                        ])
                        : const ColorFilter.matrix([
                          0.85,
                          0,
                          0,
                          0,
                          0,
                          0,
                          0.85,
                          0,
                          0,
                          0,
                          0,
                          0,
                          0.85,
                          0,
                          0,
                          1,
                          1,
                          1,
                          0,
                          -250,
                        ]),
                child: const SizedBox(
                  width: 65,
                  height: 65,
                  child: RiveAnimation.asset(
                    'assets/animations/loading_hand.riv',
                    fit: BoxFit.contain,
                  ),
                ),
              ),
            ),
          ],
        ).animate().fadeIn(duration: 300.ms),
      );
    }
  }

  /// Welcome — staggered line-by-line entrance.
  Widget _welcome(AppColorScheme colors) {
    {
      final lines = text.split('\n').where((l) => l.isNotEmpty).toList();
      return Padding(
        padding: const EdgeInsets.only(top: 12, bottom: 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            for (int i = 0; i < lines.length; i++)
              Padding(
                    // Extra gap after "Hey, I'm Jeff." (first line)
                    padding: EdgeInsets.only(bottom: i == 0 ? 14 : 0),
                    child: Text(
                      lines[i],
                      style: AppTypography.hero28.copyWith(
                        fontWeight: FontWeight.w700,
                        color: colors.textPrimary,
                        height: 1.08,
                        letterSpacing: -0.5,
                      ),
                    ),
                  )
                  .animate()
                  .fadeIn(
                    duration: 600.ms,
                    delay: (300 + i * 120).ms,
                    curve: Curves.easeOut,
                  )
                  .slideY(
                    begin: 0.2,
                    end: 0,
                    duration: 700.ms,
                    delay: (300 + i * 120).ms,
                    curve: Curves.easeOutCubic,
                  ),
          ],
        ),
      );
    }
  }

  static bool _isVisual(JeffSegment seg) =>
      seg is JeffTableSpec || seg is JeffChartSpec;

  /// Regular AI response. Prose paragraphs are the readability-sensitive case,
  /// so they sit lighter (w600) with generous line-height and near-neutral
  /// tracking. Jeff can interleave native table/chart blocks (ub:table /
  /// ub:chart) and, since ADR 021, markdown structure on the long register —
  /// all parsed here and rendered inline.
  Widget _prose(BuildContext context, AppColorScheme colors, String body) {
    // A structured answer is a different reading job from a one-line verdict.
    // 25pt hero type is right for "you're $40 over on shopping" and wrong for
    // 600 words with headings — at that length it stops being emphatic and
    // starts being a wall.
    final segments = parseJeffMessage(body);
    final isLong = body.length > 320 || segments.any((s) => s is JeffMarkdown);
    // The long register drops to w500 so **bold** has somewhere to go.
    // Quicksand tops out at w700 (see AppTypography), so w600 body would leave
    // emphasis exactly one step heavier — which in a rounded geometric face is
    // invisible at 17px. Verified by looking: at w600 body the bolded dollar
    // figures were indistinguishable from the sentence around them, which
    // defeats the only inline treatment the long register has.
    //
    // The short register keeps w600 at 25px, where it is display type and the
    // weight is doing a different job.
    final proseStyle = AppTypography.hero28.copyWith(
      fontWeight: isLong ? FontWeight.w500 : FontWeight.w600,
      fontSize: isLong ? 17 : 25,
      color: colors.textPrimary,
      height: isLong ? 1.5 : 1.4,
      letterSpacing: isLong ? 0 : -0.2,
    );

    final content = Padding(
      padding: const EdgeInsets.only(top: 24, bottom: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final (i, seg) in segments.indexed) ...[
            // Two visuals back to back need air between them. Each block brings
            // only its own ~12px, which reads as one tall chart with a line
            // through it rather than two answers to two questions. Prose in
            // between does this job on its own, so the gap is only for the case
            // where there is none.
            if (i > 0 && _isVisual(seg) && _isVisual(segments[i - 1]))
              const SizedBox(height: 20),
            switch (seg) {
              JeffProse(:final text) =>
                Text(_stripEmphasis(text), style: proseStyle),
              JeffMarkdown m => JeffMarkdownBlock(spec: m, baseStyle: proseStyle),
              JeffTableSpec s => JeffTable(spec: s),
              JeffChartSpec s => JeffChart(spec: s),
              // Figures are drawn by the new chat screen (screens/jeff_screen.dart),
              // which puts the verdict on them. This older renderer skips them.
              JeffFigureSpec _ => const SizedBox.shrink(),
            },
          ],
          if (toolLabel != null) _ToolLine(label: toolLabel!, colors: colors),
        ],
      ),
    );

    // The entrance animation is for a message that ARRIVES. A streaming one is
    // already on screen and re-running it per delta would strobe.
    if (streamingText != null) return content;
    return content
        .animate()
        .fadeIn(duration: 300.ms)
        .slideY(begin: 0.03, end: 0, duration: 300.ms, curve: Curves.easeOut);
  }
}

/// "Checking your transactions…" — shown only while a tool is running.
class _ToolLine extends StatelessWidget {
  const _ToolLine({required this.label, required this.colors});

  final ValueNotifier<String?> label;
  final AppColorScheme colors;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<String?>(
      valueListenable: label,
      builder: (context, value, _) {
        if (value == null) return const SizedBox.shrink();
        return Padding(
          padding: const EdgeInsets.only(top: 12),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              SizedBox(
                width: 12,
                height: 12,
                child: CircularProgressIndicator(
                  strokeWidth: 1.5,
                  color: colors.textSecondary,
                ),
              ),
              const SizedBox(width: 8),
              Text(
                '$value\u2026',
                style: AppTypography.body14.copyWith(color: colors.textSecondary),
              ),
            ],
          ),
        ).animate().fadeIn(duration: 200.ms);
      },
    );
  }
}
