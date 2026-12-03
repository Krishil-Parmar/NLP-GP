import 'package:flutter/material.dart';

import 'velm_ramp.dart';

class AppColors {
  AppColors._();

  /// The default theme's schemes.
  ///
  /// Kept as `AppColors.light` / `AppColors.dark` because a great deal of code
  /// and every existing test names them, but they are no longer *the* palette:
  /// they are Acapulco's. A widget must resolve its scheme from the context
  /// (`context.velmColors`) so it follows the user's chosen theme. These stay
  /// for tests, painters with no context, and the pre-first-frame default.
  static final AppColorScheme light = VelmColorScheme(
    ramp: kDefaultVelmTheme.ramp,
    isDark: false,
  );
  static final AppColorScheme dark = VelmColorScheme(
    ramp: kDefaultVelmTheme.ramp,
    isDark: true,
  );

  /// Every theme's scheme for a mode, built once.
  static AppColorScheme of(VelmTheme theme, {required bool isDark}) =>
      _cache[(theme, isDark)] ??=
          VelmColorScheme(ramp: theme.ramp, isDark: isDark);
  static final Map<(VelmTheme, bool), AppColorScheme> _cache = {};

  // ── Card Accent Colors (theme-independent) ──
  static const cardGreenLightBg = Color(0xFF86C3B0);
  static const cardGreenDarkBg = Color(0xFF4A7A6C);
  static const cardGreenText = Color(0xFF0F1F18);

  static const cardBlueLightBg = Color(0xFF8ACBFF);
  static const cardBlueDarkBg = Color(0xFF3B82F6);
  static const cardBlueText = Color(0xFF0F172A);

  static const cardPinkAccent = Color(0xFFFF73AB);
}

abstract class AppColorScheme {
  const AppColorScheme();

  Color get background;
  Color get surface;
  Color get textPrimary;
  Color get textSecondary;
  Color get divider;
  Color get accentPrimary;
  Color get accentSecondary;
  Color get good;
  Color get warn;
  Color get bad;

  /// Which mode this scheme belongs to.
  ///
  /// Carried on the scheme because the alternative — `colors == AppColors.dark`
  /// — was an identity check against a single const instance, and that stops
  /// being true the moment there is one scheme per theme. It silently reported
  /// "light" for a dark Casal user and picked the wrong chart colours.
  bool get isDark;

  /// Categorical chart colours, derived from the theme's ramp so a graph
  /// repaints with the rest of the app. Separated by lightness rather than
  /// hue, because a themed chart is monochromatic by construction.
  Color get chartDeep;
  Color get chartMid;
  Color get chartLight;

  /// The dashboard's filled hero card and the balance tiles beside it, plus
  /// the text that sits on them.
  Color get heroSurface;
  Color get tileSurface;
  Color get onCard;
}

/// A scheme built from a [VelmRamp] and a mode.
///
/// Text and the semantic trio (`good`/`warn`/`bad`) are deliberately NOT
/// themed. Text stays neutral so legibility never depends on which palette
/// someone picked, and a negative balance has to be red under every theme —
/// meaning that shifts with decoration is not meaning.
class VelmColorScheme extends AppColorScheme {
  const VelmColorScheme({required VelmRamp ramp, required bool isDark})
      : _ramp = ramp,
        _dark = isDark;

  final VelmRamp _ramp;
  final bool _dark;

  @override bool get isDark => _dark;

  @override Color get background => _ramp.background(_dark);
  @override Color get surface => _ramp.surface(_dark);
  @override Color get divider => _ramp.divider(_dark);
  @override Color get accentPrimary => _ramp.accent(_dark);
  @override Color get accentSecondary => _ramp.accentSecondary(_dark);

  @override Color get chartDeep => _ramp.chartDeep(_dark);
  @override Color get chartMid => _ramp.chartMid(_dark);
  @override Color get chartLight => _ramp.chartLight(_dark);

  @override Color get heroSurface => _ramp.heroSurface(_dark);
  @override Color get tileSurface => _ramp.tileSurface(_dark);
  @override Color get onCard => _ramp.onCard(_dark);

  @override Color get textPrimary =>
      _dark ? const Color(0xFFF5F5F7) : const Color(0xFF0B0D12);
  @override Color get textSecondary =>
      _dark ? const Color(0xFF8E8E93) : const Color(0xFF5B6472);

  @override Color get good =>
      _dark ? const Color(0xFF30D98B) : const Color(0xFF19C37D);
  @override Color get warn =>
      _dark ? const Color(0xFFFFD060) : const Color(0xFFFFB020);
  @override Color get bad =>
      _dark ? const Color(0xFFFF6B6B) : const Color(0xFFFF4D4D);
}


/// Carries the resolved scheme down the tree.
///
/// A `ThemeExtension` rather than a Riverpod provider so that plain
/// `StatelessWidget`s — most of this app — can read it without becoming
/// `ConsumerWidget`s, and so a widget test can pump a theme without a
/// `ProviderScope`.
@immutable
class VelmColorsExtension extends ThemeExtension<VelmColorsExtension> {
  const VelmColorsExtension(this.colors);

  final AppColorScheme colors;

  @override
  VelmColorsExtension copyWith({AppColorScheme? colors}) =>
      VelmColorsExtension(colors ?? this.colors);

  /// Themes are discrete choices, not a continuum: half of Casal blended into
  /// half of Old Rose is a colour nobody picked. Snap at the midpoint.
  @override
  VelmColorsExtension lerp(VelmColorsExtension? other, double t) =>
      t < 0.5 ? this : (other ?? this);
}

extension VelmColorsContext on BuildContext {
  /// The colour scheme for the user's chosen theme and the current mode.
  ///
  /// Replaces `context.velmColors`, which hardcoded one
  /// palette. Falls back to the default theme's scheme when no extension is
  /// installed — a bare `MaterialApp` in a test still renders correctly rather
  /// than throwing.
  AppColorScheme get velmColors {
    final theme = Theme.of(this);
    return theme.extension<VelmColorsExtension>()?.colors ??
        (theme.brightness == Brightness.dark ? AppColors.dark : AppColors.light);
  }
}
