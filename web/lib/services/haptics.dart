import 'package:flutter/services.dart';

/// The app's entire haptic vocabulary — three dialects, nothing else, ever.
/// The coherence is the feel. See `docs/frontend/haptics.md` for the full spec.
///
/// - [press]   — "this *does* something"        (light impact, on touch-down)
/// - [select]  — "this *chooses* among options"  (selection click; only on change)
/// - [dribble] — "you *made* something" 🎉        (decaying bounce; create/confirm)
///
/// To soften the whole app, change the primitive mappings here only.
abstract final class Haptics {
  /// Fires on touch-down with the press animation (see `TapScale`). The
  /// strongest primitive used for a single tap.
  static void press() => HapticFeedback.lightImpact();

  /// The subtlest tick — for choosing among options. Callers must only invoke
  /// this on an *actual* state change (re-selecting the active option = silence).
  static void select() => HapticFeedback.selectionClick();

  /// Signature move: a bouncing ball settling — each bounce weaker and sooner
  /// than the last (medium → light → tick → tick, ~215ms + final tick).
  ///
  /// Fire-and-forget — never `await` this in a UI flow; let the navigation/save
  /// proceed while the bounce plays out. Used sparingly (create/confirm only).
  static Future<void> dribble() async {
    await HapticFeedback.mediumImpact();
    await Future<void>.delayed(const Duration(milliseconds: 90));
    await HapticFeedback.lightImpact();
    await Future<void>.delayed(const Duration(milliseconds: 70));
    await HapticFeedback.selectionClick();
    await Future<void>.delayed(const Duration(milliseconds: 55));
    await HapticFeedback.selectionClick();
  }
}
