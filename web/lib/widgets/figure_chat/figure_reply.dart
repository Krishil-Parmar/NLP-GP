import 'package:flutter/material.dart';

import '../ai/jeff_rich.dart';
import 'figure_style.dart';
import 'figures.dart';
import 'verdict.dart';

/// One of Jeff's replies, laid out so the figure carries the message.
///
///  * With a ub:figure, the verdict is drawn on the figure.
///  * With only a chart or table, the verdict is the headline above it.
///  * With no visual, the verdict is the headline, alone.
///
/// The rest of the reply follows as body text, at reading width.
class FigureReplyView extends StatelessWidget {
  const FigureReplyView({
    super.key,
    required this.text,
    required this.large,
    required this.animate,
  });

  final String text;

  /// The latest turn is drawn full size; older ones step down.
  final bool large;

  /// Figures grow in only on the reply that is arriving now.
  final bool animate;

  @override
  Widget build(BuildContext context) {
    final reply = layoutReply(text);
    final figure = reply.figure;
    final verdict = reply.verdict;
    final children = <Widget>[];

    if (figure != null) {
      children.add(FigureView(
        key: const ValueKey('figure'),
        spec: figure,
        verdict: verdict,
        large: large,
        animate: animate,
      ));
    } else if (verdict != null) {
      children.add(Text(
        verdict,
        style: FigureType.display(large ? 44 : 30),
      ));
    }

    for (final seg in reply.rest) {
      if (children.isNotEmpty) {
        children.add(SizedBox(height: seg is JeffProse ? 18 : 28));
      }
      children.add(switch (seg) {
        JeffProse(:final text) => _Body(text: text),
        JeffMarkdown m => _Markdown(spec: m),
        JeffChartSpec s => FigureChart(spec: s, animate: animate),
        JeffTableSpec s => ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 800),
            child: FigureTable(spec: s),
          ),
        // A second figure in one reply: the prompt asks for at most one, so
        // draw it plainly, without a verdict on it.
        JeffFigureSpec s => FigureView(spec: s, verdict: null, large: false, animate: animate),
      });
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: children,
    );
  }
}

final TextStyle _bodyStyle = FigureType.text(19, color: FigureColors.body, height: 1.6);
final TextStyle _boldStyle =
    FigureType.text(19, weight: FontWeight.w700, color: FigureColors.ink, height: 1.6);

class _Body extends StatelessWidget {
  const _Body({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) {
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 800),
      child: Text.rich(TextSpan(children: boldSpans(text, _bodyStyle, _boldStyle))),
    );
  }
}

class _Markdown extends StatelessWidget {
  const _Markdown({required this.spec});
  final JeffMarkdown spec;

  @override
  Widget build(BuildContext context) {
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 800),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final (i, node) in spec.blocks.indexed)
            Padding(
              padding: EdgeInsets.only(
                top: i == 0
                    ? 0
                    : switch (node.kind) {
                        JeffMarkdownKind.heading => 22,
                        JeffMarkdownKind.bullet => 6,
                        JeffMarkdownKind.paragraph => 12,
                      },
              ),
              child: switch (node.kind) {
                JeffMarkdownKind.heading => Text(
                    node.text.replaceAll('**', ''),
                    style: FigureType.text(22, weight: FontWeight.w800, height: 1.3),
                  ),
                JeffMarkdownKind.bullet => Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(top: 12, right: 12),
                        child: Container(width: 7, height: 7, color: FigureColors.red),
                      ),
                      Expanded(
                        child: Text.rich(
                          TextSpan(children: boldSpans(node.text, _bodyStyle, _boldStyle)),
                        ),
                      ),
                    ],
                  ),
                JeffMarkdownKind.paragraph => Text.rich(
                    TextSpan(children: boldSpans(node.text, _bodyStyle, _boldStyle)),
                  ),
              },
            ),
        ],
      ),
    );
  }
}
