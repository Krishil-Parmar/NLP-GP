import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

/// App-wide type scale. Family: **Quicksand** (a rounded geometric sans).
///
/// Weight system: the scale sits one step heavier than it did for the Gen-Z
/// product — **Bold (w700)** for headers, hero numbers and captions, **SemiBold
/// (w600)** for body. Quicksand is a rounded geometric face and reads soft at
/// light weights; a finance product full of dense numeric content needs the
/// extra stroke to feel authoritative and to hold up against a $-figure at
/// 48px. w700 is Quicksand's ceiling, so this is the top of the ramp: styles
/// that were already w700 stay put rather than overflowing into a weight the
/// family does not have.
class AppTypography {
  AppTypography._();

  static TextStyle _base(double size, FontWeight weight) {
    return GoogleFonts.quicksand(
      fontSize: size,
      fontWeight: weight,
    );
  }

  // ── Caption: 11–13px bold ──
  static final caption11 = _base(11, FontWeight.w700);
  static final caption12 = _base(12, FontWeight.w700);
  static final caption13 = _base(13, FontWeight.w700);

  // ── Body: 14–15px semibold/bold ──
  static final body14 = _base(14, FontWeight.w600);
  static final body14Semi = _base(14, FontWeight.w700);
  static final body14Bold = _base(14, FontWeight.w700);
  static final body15 = _base(15, FontWeight.w600);
  static final body15Semi = _base(15, FontWeight.w700);

  // ── Section header: 18–24px bold ──
  static final sectionHeader18 = _base(18, FontWeight.w700);
  static final sectionHeader20 = _base(20, FontWeight.w700);
  static final sectionHeader24 = _base(24, FontWeight.w700);

  // ── Title: 34px bold ──
  static final title34 = _base(34, FontWeight.w700);

  // ── Hero number: 28–48px bold ──
  static final hero28 = _base(28, FontWeight.w700);
  static final hero32 = _base(32, FontWeight.w700);
  static final hero42 = _base(42, FontWeight.w700);
  static final hero48 = _base(48, FontWeight.w700);

  // ── Tab label: 11px semibold ──
  static final tabLabel = _base(11, FontWeight.w600);

  // ── Header wordmark: 28px bold ──
  static final wordmark = _base(28, FontWeight.w700);
}
