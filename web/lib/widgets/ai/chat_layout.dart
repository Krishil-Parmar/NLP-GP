import 'package:flutter/widgets.dart';

import '../../theme/breakpoints.dart';

/// How the Jeff screen lays out at each width.
///
/// Pure, so the decisions can be tested without pumping a widget — the same
/// reason the Money Map charts split geometry from painting. The failures here
/// are silent ones: a chat column that reads fine on a phone and stretches to
/// 1300pt on a desktop is not an error, it is just bad, and nothing catches it
/// except looking.
///
/// ## Why the reading column is narrower than the shell's content column
///
/// `AppShell` already caps content at `Breakpoints.contentWidthFor(...)`, which
/// runs to 1320pt. That is right for a dashboard of cards and wrong for prose:
/// past roughly 75 characters the eye loses the line it is on when it sweeps
/// back to the left margin, which is why books, newspapers and every reading
/// app converge on a similar measure. Jeff's replies are prose, so they get a
/// prose column and the leftover width goes to the conversation list instead of
/// to longer lines.
/// Identifies the reading column, so its width can be asserted on.
///
/// A key rather than a comment because the failure mode is silent: a chat
/// column at half its intended measure throws nothing, fails no data test, and
/// reads as "a bit narrow" to anyone who has not seen it correct. It is exactly
/// the bug that shipped when the shell's gutter and the chat's own gutter were
/// applied one inside the other.
const Key kJeffChatColumnKey = Key('jeff.chat-column');

class ChatLayout {
  const ChatLayout({
    required this.showSidebar,
    required this.sidebarWidth,
    required this.readingWidth,
    required this.horizontalPadding,
    required this.bubbleMaxFraction,
  });

  /// Whether the saved-conversation list is shown beside the chat.
  ///
  /// Below `expanded` it lives behind the header instead, in a sheet — a
  /// permanent panel on an iPad in portrait would take a third of the width
  /// from the thing the user came for.
  final bool showSidebar;

  final double sidebarWidth;

  /// Max width of the message column.
  final double readingWidth;

  final double horizontalPadding;

  /// Share of the reading column a user's own message may occupy.
  ///
  /// Their turn is short and known; letting it run the full measure makes the
  /// conversation read as two columns of equal weight rather than a question
  /// and an answer.
  final double bubbleMaxFraction;

  /// Derived from the width the chat actually has, NOT from the window.
  ///
  /// Those are the same number in the standalone harness and nowhere else. In
  /// the app the shell spends 248pt on navigation before this screen sees a
  /// pixel, so a 1280 window is a 1032 pane — `expanded`, not `large`. Reading
  /// the window picked the sidebar and the measure for a width that was never
  /// available, and the result was a 398pt reading column that looked correct
  /// in the preview because the preview had no shell.
  static ChatLayout forWidth(double width) => forSize(Breakpoints.of(width));

  /// Only for a surface that genuinely owns the whole window.
  static ChatLayout of(BuildContext context) => forSize(context.windowSize);

  static ChatLayout forSize(WindowSize size) {
    switch (size) {
      case WindowSize.compact:
        // Unchanged from what ships today: the phone layout is well tuned and
        // this work is about the other three.
        return const ChatLayout(
          showSidebar: false,
          sidebarWidth: 0,
          readingWidth: double.infinity,
          horizontalPadding: 20,
          bubbleMaxFraction: 0.85,
        );
      case WindowSize.medium:
        // iPad portrait, iPhone landscape. Room to breathe, not room for a
        // second pane.
        return const ChatLayout(
          showSidebar: false,
          sidebarWidth: 0,
          readingWidth: 620,
          horizontalPadding: 24,
          bubbleMaxFraction: 0.8,
        );
      case WindowSize.expanded:
        return const ChatLayout(
          showSidebar: true,
          sidebarWidth: 260,
          readingWidth: 680,
          horizontalPadding: 28,
          bubbleMaxFraction: 0.75,
        );
      case WindowSize.large:
        // The column stops growing here. More width buys a wider gutter and a
        // slightly roomier sidebar, never a longer line.
        return const ChatLayout(
          showSidebar: true,
          sidebarWidth: 280,
          readingWidth: 720,
          horizontalPadding: 32,
          bubbleMaxFraction: 0.72,
        );
    }
  }

  /// The width the message column actually gets, given what is available.
  ///
  /// Clamped rather than fixed: at `medium` the window can be narrower than the
  /// nominal reading width (an iPad in a half-width Split View is 507pt), and
  /// a column wider than its container overflows rather than scrolling.
  double columnWidth(double available) {
    final usable = available - horizontalPadding * 2;
    if (usable <= 0) return 0;
    return readingWidth.isFinite && usable > readingWidth ? readingWidth : usable;
  }
}
