import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_fonts/google_fonts.dart';
import 'app_colors.dart';
import 'velm_ramp.dart';

class AppTheme {
  AppTheme._();

  /// Native page transitions: Cupertino slide on iOS/macOS so the
  /// edge-swipe-back gesture works on every pushed route. Android keeps its
  /// platform default. (CustomTransitionPage disables the interactive pop
  /// gesture, so routes use plain builders — see app_router.dart.)
  static const _pageTransitions = PageTransitionsTheme(
    builders: {
      TargetPlatform.iOS: CupertinoPageTransitionsBuilder(),
      TargetPlatform.macOS: CupertinoPageTransitionsBuilder(),
      TargetPlatform.android: ZoomPageTransitionsBuilder(),
    },
  );

  /// The default theme's light ThemeData. Retained because preview harnesses
  /// and tests name it directly; the app itself uses [lightFor].
  static ThemeData get light => lightFor(kDefaultVelmTheme);

  /// The default theme's dark ThemeData. See [light].
  static ThemeData get dark => darkFor(kDefaultVelmTheme);

  static ThemeData lightFor(VelmTheme theme) {
    final colors = AppColors.of(theme, isDark: false);
    return ThemeData(
      brightness: Brightness.light,
      scaffoldBackgroundColor: colors.background,
      pageTransitionsTheme: _pageTransitions,
      colorScheme: ColorScheme.light(
        primary: colors.accentPrimary,
        secondary: colors.accentSecondary,
        surface: colors.surface,
        error: colors.bad,
      ),
      textTheme: GoogleFonts.quicksandTextTheme(
        ThemeData.light().textTheme,
      ),
      extensions: [VelmColorsExtension(colors)],
      dividerColor: colors.divider,
      splashColor: Colors.transparent,
      highlightColor: Colors.transparent,
      // Light status bar
      appBarTheme: const AppBarTheme(
        systemOverlayStyle: SystemUiOverlayStyle.dark,
      ),
    );
  }

  static ThemeData darkFor(VelmTheme theme) {
    final colors = AppColors.of(theme, isDark: true);
    return ThemeData(
      brightness: Brightness.dark,
      scaffoldBackgroundColor: colors.background,
      pageTransitionsTheme: _pageTransitions,
      // Pure black canvas for OLED — pixels fully off
      canvasColor: Colors.black,
      colorScheme: ColorScheme.dark(
        primary: colors.accentPrimary,
        secondary: colors.accentSecondary,
        surface: colors.surface,
        error: colors.bad,
      ),
      textTheme: GoogleFonts.quicksandTextTheme(
        ThemeData.dark().textTheme,
      ),
      extensions: [VelmColorsExtension(colors)],
      dividerColor: colors.divider,
      splashColor: Colors.transparent,
      highlightColor: Colors.transparent,
      // OLED: bottom sheets, dialogs also use true black
      bottomSheetTheme: const BottomSheetThemeData(
        backgroundColor: Colors.black,
        modalBackgroundColor: Colors.black,
      ),
      dialogTheme: const DialogThemeData(
        backgroundColor: Color(0xFF0A0A0A),
      ),
      // Light status bar icons on dark bg
      appBarTheme: const AppBarTheme(
        systemOverlayStyle: SystemUiOverlayStyle.light,
      ),
    );
  }
}
