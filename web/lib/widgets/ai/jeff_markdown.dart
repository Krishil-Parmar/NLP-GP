import 'package:flutter/material.dart';

import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';
import 'jeff_rich.dart';

/// Renders Jeff's long-register structure: headings, bullets, and `**bold**`
/// inside a line (ADR 021).
///
/// An allow-list, not a markdown renderer. Three constructs, each mapped to an
/// `AppTypography` token — no third-party markdown package, because a package
/// brings link handling, image loading and raw HTML along with it, and none of
/// those belong on a screen showing someone's finances with content a language
/// model wrote.
///
/// Bold is the one inline treatment that survives, because the thing worth
/// emphasising in a financial answer is always a number, and a number that
/// stands out is the difference between a paragraph you skim and one you read.
class JeffMarkdownBlock extends StatelessWidget {
  const JeffMarkdownBlock({
    super.key,
    required this.spec,
    required this.baseStyle,
  });

  final JeffMarkdown spec;
  final TextStyle baseStyle;

  @override
  Widget build(BuildContext context) {
    final colors = context.velmColors;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (var i = 0; i < spec.blocks.length; i++)
          Padding(
            padding: EdgeInsets.only(
              // A heading needs air above it, but not when it opens the answer.
              top: switch (spec.blocks[i].kind) {
                JeffMarkdownKind.heading => i == 0 ? 0 : 18,
                JeffMarkdownKind.bullet => 6,
                JeffMarkdownKind.paragraph => i == 0 ? 0 : 12,
              },
            ),
            child: switch (spec.blocks[i].kind) {
              // A heading has to win on size AND weight, because the family
              // gives it only one weight step over the body. sectionHeader20
              // (20/w700) against 17/w500 reads as a heading at a glance;
              // sectionHeader18 did not.
              JeffMarkdownKind.heading => Text(
                  spec.blocks[i].text,
                  style: AppTypography.sectionHeader20.copyWith(
                    color: colors.textPrimary,
                    height: 1.25,
                    letterSpacing: -0.3,
                  ),
                ),
              JeffMarkdownKind.bullet => _Bullet(
                  text: spec.blocks[i].text,
                  style: baseStyle,
                  colors: colors,
                ),
              JeffMarkdownKind.paragraph => _RichLine(
                  text: spec.blocks[i].text,
                  style: baseStyle,
                ),
            },
          ),
      ],
    );
  }
}

class _Bullet extends StatelessWidget {
  const _Bullet({required this.text, required this.style, required this.colors});

  final String text;
  final TextStyle style;
  final AppColorScheme colors;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // Centred on the FIRST LINE's box, not the paragraph's — a two-line
        // bullet would otherwise put the dot halfway down the block. Derived
        // from the line height rather than the font size, so it stays put if
        // either changes.
        Padding(
          padding: EdgeInsets.only(
            top: ((style.fontSize ?? 17) * (style.height ?? 1.5) - 4) / 2,
          ),
          child: Container(
            width: 4,
            height: 4,
            decoration: BoxDecoration(
              color: colors.accentPrimary,
              shape: BoxShape.circle,
            ),
          ),
        ),
        const SizedBox(width: 10),
        Expanded(child: _RichLine(text: text, style: style)),
      ],
    );
  }
}

/// A line with `**bold**` spans resolved.
class _RichLine extends StatelessWidget {
  const _RichLine({required this.text, required this.style});

  final String text;
  final TextStyle style;

  // Non-greedy so `**a** and **b**` yields two spans, not one spanning both.
  static final _bold = RegExp(r'\*\*(.+?)\*\*');

  @override
  Widget build(BuildContext context) {
    final spans = <TextSpan>[];
    var cursor = 0;
    for (final match in _bold.allMatches(text)) {
      if (match.start > cursor) {
        spans.add(TextSpan(text: text.substring(cursor, match.start)));
      }
      spans.add(
        TextSpan(
          text: match.group(1),
          // w700, not w800: Quicksand has no w800, so asking for one silently
          // resolves to w700 anyway — naming the real weight makes it obvious
          // that the contrast comes from the BODY being lighter, not from bold
          // being heavier.
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
      );
      cursor = match.end;
    }
    if (cursor < text.length) spans.add(TextSpan(text: text.substring(cursor)));

    return Text.rich(TextSpan(style: style, children: spans));
  }
}
