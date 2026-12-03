import 'package:flutter/material.dart';

import '../theme/app_colors.dart';
import '../theme/breakpoints.dart';

/// Standard widths for the app's overlays.
///
/// Every dialog and sheet in Velm was originally written for a phone, where a
/// full-width surface is correct. On a 1440px browser window the same code
/// stretches a paragraph of body copy across the entire display — a line
/// length nobody can read, with a call-to-action button a metre wide. These
/// caps exist so that never happens again, and so the numbers are decided in
/// one place rather than re-guessed per dialog.
abstract final class DialogWidth {
  /// Explainers and confirmations. Roughly 60-70 characters per line, which
  /// is the readable range for body text.
  static const double compact = 400;

  /// Forms and pickers — enough for a label/field pair without feeling empty.
  static const double standard = 520;

  /// List-heavy panels (Customize, category pickers).
  static const double wide = 620;
}

/// A centered dialog that never grows past [maxWidth].
///
/// Use instead of `showDialog(builder: (_) => Dialog(...))` directly, which
/// has no intrinsic width limit.
Future<T?> showVelmDialog<T>({
  required BuildContext context,
  required WidgetBuilder builder,
  double maxWidth = DialogWidth.compact,
  bool barrierDismissible = true,
}) {
  final colors = context.velmColors;

  return showDialog<T>(
    context: context,
    barrierDismissible: barrierDismissible,
    builder:
        (ctx) => Dialog(
          backgroundColor: colors.surface,
          // Horizontal inset matters on a phone, where the cap never binds.
          insetPadding: const EdgeInsets.symmetric(
            horizontal: 24,
            vertical: 40,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(24),
            side: BorderSide(color: colors.divider),
          ),
          child: ConstrainedBox(
            constraints: BoxConstraints(maxWidth: maxWidth),
            child: builder(ctx),
          ),
        ),
  );
}

/// A bottom sheet on phones, a centered dialog everywhere else.
///
/// A sheet sliding up from the bottom edge of a desktop display is a phone
/// idiom applied where it does not belong; above the compact breakpoint this
/// presents the same content as a dialog instead.
Future<T?> showVelmSheet<T>({
  required BuildContext context,
  required WidgetBuilder builder,
  double maxWidth = DialogWidth.standard,
}) {
  final colors = context.velmColors;

  if (context.windowSize.hasSideNav) {
    return showVelmDialog<T>(
      context: context,
      builder: builder,
      maxWidth: maxWidth,
    );
  }
  return showModalBottomSheet<T>(
    context: context,
    backgroundColor: colors.surface,
    isScrollControlled: true,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
    ),
    builder: builder,
  );
}

/// Shows [builder] as a popover anchored beside [anchorKey]'s widget.
///
/// For small explanations attached to a specific control — an info icon, say —
/// where a centered modal is disproportionate: it dims the whole page and
/// drops the answer far from the question that prompted it. On compact
/// windows there is no room to float anything, so it falls back to a
/// centered dialog.
///
/// The popover is clamped inside the viewport, so a trigger near an edge
/// still produces a fully visible panel.
Future<T?> showVelmPopover<T>({
  required BuildContext context,
  required GlobalKey anchorKey,
  required WidgetBuilder builder,
  double width = 340,
  double gap = 8,
}) {
  final colors = context.velmColors;

  final anchorBox = anchorKey.currentContext?.findRenderObject() as RenderBox?;

  // No anchor to attach to (or a window too small to float in) — a centered
  // dialog is the honest fallback rather than a popover in the corner.
  if (anchorBox == null || !context.windowSize.hasSideNav) {
    return showVelmDialog<T>(
      context: context,
      builder: builder,
      maxWidth: DialogWidth.compact,
    );
  }

  // ABSOLUTE screen coordinates, deliberately with no `ancestor`.
  //
  // Measuring against `Overlay.of(context)` is the obvious approach and it is
  // wrong here: go_router's StatefulShellRoute nests a Navigator (and so an
  // Overlay) per branch, so the nearest overlay is the branch's content box —
  // a fraction of the window. `showDialog` then renders into the ROOT
  // overlay, so the popover was positioned in one coordinate space and
  // measured in another, landing hundreds of pixels from its trigger.
  final anchor = anchorBox.localToGlobal(Offset.zero) & anchorBox.size;
  final screen = MediaQuery.sizeOf(context);

  // Prefer right-aligned to the trigger (info icons sit at a card's top-right,
  // so opening leftward keeps the panel over the card it explains).
  var left = anchor.right - width;
  left = left.clamp(
    12.0,
    (screen.width - width - 12).clamp(12.0, double.infinity),
  );

  // Below the trigger, unless that would run off the bottom.
  final spaceBelow = screen.height - anchor.bottom - gap;
  final opensDownward = spaceBelow > 220;
  final maxHeight = (opensDownward ? spaceBelow : anchor.top - gap).clamp(
    160.0,
    460.0,
  );

  return showDialog<T>(
    context: context,
    // A popover explains without taking over: no full-screen scrim.
    barrierColor: Colors.transparent,
    // The Stack below positions in absolute screen coordinates, so it must
    // not be inset by a SafeArea or every offset shifts by the notch.
    useSafeArea: false,
    builder:
        (ctx) => Stack(
          children: [
            Positioned(
              left: left,
              top: opensDownward ? anchor.bottom + gap : null,
              bottom: opensDownward ? null : screen.height - anchor.top + gap,
              width: width,
              child: Material(
                color: colors.surface,
                elevation: 12,
                shadowColor: Colors.black.withValues(alpha: 0.28),
                borderRadius: BorderRadius.circular(18),
                clipBehavior: Clip.antiAlias,
                child: ConstrainedBox(
                  constraints: BoxConstraints(maxHeight: maxHeight),
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(18),
                      border: Border.all(color: colors.divider),
                    ),
                    child: builder(ctx),
                  ),
                ),
              ),
            ),
          ],
        ),
  );
}
