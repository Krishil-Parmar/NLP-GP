import 'package:flutter/widgets.dart';

/// Window size classes, following the Material 3 / Apple size-class split.
///
/// Velm ships to iPhone, iPad and the web from one codebase, so layout keys off
/// the **width actually available to the app**, never off the device. That
/// distinction matters: an iPad in a 1/3 Split View is 320pt wide and must
/// render the phone layout, while an iPhone 15 Pro Max in landscape is 932pt
/// wide and can afford the rail. Asking "is this an iPad?" gets both wrong.
enum WindowSize {
  /// < 600 — iPhone portrait, iPad narrow Split View. Bottom nav.
  compact,

  /// 600–839 — iPad portrait, iPad half Split View, iPhone landscape. Rail.
  medium,

  /// 840–1199 — iPad landscape, small desktop windows. Labelled sidebar.
  expanded,

  /// >= 1200 — MacBook and desktop displays. Sidebar + a content gutter, so a
  /// 27" display doesn't stretch one card across 2000px.
  large;

  bool get isCompact => this == WindowSize.compact;

  /// True once there is room for a persistent side nav instead of a bottom bar.
  bool get hasSideNav => this != WindowSize.compact;

  /// True where the product calls itself "Dashboard" rather than "Home".
  bool get usesDashboardLabel => this != WindowSize.compact;
}

/// Width boundaries, in logical pixels.
abstract final class Breakpoints {
  /// Canonical Material 3 width breakpoints, so Velm's layout agrees with the
  /// platform convention every other adaptive app follows rather than with a
  /// set of numbers invented here.
  /// https://developer.android.com/develop/adaptive-apps/guides/use-window-size-classes
  ///
  /// M3 also defines extra-large at >= 1600. Velm collapses it into [large]:
  /// past [maxContentWidth] the layout gutters rather than adding panes, so a
  /// fifth class would not change anything that renders.
  static const double medium = 600;
  static const double expanded = 840;
  static const double large = 1200;

  /// Widest the content column is allowed to grow. Past this the layout
  /// gutters instead of stretching — long horizontal reads are worse than
  /// whitespace.
  static const double maxContentWidth = 1320;

  /// Share of the available width the content column takes once there is room
  /// to spare.
  ///
  /// Content filling every pixel beside the navigation reads as a web page that
  /// forgot to stop, not as an app. Apple's own multi-column layouts leave a
  /// standing margin on both sides at every size, and that symmetric breathing
  /// room is most of why they feel composed. This is that margin, expressed as
  /// a fraction so it grows with the window instead of being a fixed inset that
  /// looks mean at 1200 and invisible at 2560.
  static const double contentFraction = 0.72;

  /// Below this the gutter is dropped entirely.
  ///
  /// A fraction applied blindly turns an 840pt window into a 600pt column, and
  /// a transaction row has a merchant, a category, an account and an amount to
  /// fit. Narrow windows are already short of room; taking more away to make a
  /// margin is the wrong trade.
  static const double minContentWidth = 640;

  /// The content column's width, given the space left after the navigation.
  ///
  /// Grows with the window, gutters symmetrically once it can afford to, and
  /// stops at [maxContentWidth].
  static double contentWidthFor(double available) {
    if (available <= minContentWidth) return available;
    final target = available * contentFraction;
    return target.clamp(minContentWidth, maxContentWidth).toDouble();
  }

  static WindowSize of(double width) {
    if (width < medium) return WindowSize.compact;
    if (width < expanded) return WindowSize.medium;
    if (width < large) return WindowSize.expanded;
    return WindowSize.large;
  }
}

extension WindowSizeContext on BuildContext {
  /// The current window size class.
  ///
  /// Reads `MediaQuery.sizeOf` so it rebuilds on rotation and on desktop window
  /// resize, and so it reflects the app's own width rather than the screen's.
  WindowSize get windowSize => Breakpoints.of(MediaQuery.sizeOf(this).width);
}
