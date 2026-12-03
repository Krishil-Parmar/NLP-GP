/// The colour ramps behind Velm's selectable themes.
///
/// A **theme** and a **mode** are orthogonal. The mode (light/dark) decides
/// which end of a ramp is used; the theme decides which ramp. Choosing
/// "casal" survives every light/dark toggle, and toggling the mode never
/// changes which theme you are on.
///
/// Each ramp is a Tailwind-shaped 50→950 scale of one hue family. Reading a
/// colour by *step* rather than by name is what makes the accent rule below
/// expressible as one line that holds for every theme.
library;

import 'package:flutter/material.dart';

/// The themes a user can choose between.
///
/// The `id` is what gets persisted, so these strings are a storage format:
/// renaming one silently resets everybody who had it selected.
enum VelmTheme {
  acapulco('acapulco', 'Acapulco'),
  casal('casal', 'Casal'),
  yellowMetal('yellow-metal', 'Yellow Metal'),
  oldRose('old-rose', 'Old Rose'),
  wedgewood('wedgewood', 'Wedgewood'),
  stone('stone', 'Stone');

  const VelmTheme(this.id, this.label);

  /// Stable storage key. Never rename.
  final String id;

  /// What the settings screen calls it.
  final String label;

  VelmRamp get ramp => _ramps[this]!;

  static VelmTheme fromId(String? id) =>
      values.firstWhere((t) => t.id == id, orElse: () => kDefaultVelmTheme);
}

/// Velm's default. Green, so it sits closest to the brand the product already
/// had before themes existed.
const VelmTheme kDefaultVelmTheme = VelmTheme.acapulco;

/// One hue family, indexed by Tailwind-style step.
class VelmRamp {
  const VelmRamp({
    required this.s50,
    required this.s100,
    required this.s200,
    required this.s300,
    required this.s400,
    required this.s500,
    required this.s600,
    required this.s700,
    required this.s800,
    required this.s900,
    required this.s950,
  });

  final Color s50, s100, s200, s300, s400, s500, s600, s700, s800, s900, s950;

  /// The accent for a given mode.
  ///
  /// **700 in light, 400 in dark, for every theme.** These are not taste: they
  /// are the shallowest steps at which the accent clears WCAG AA (4.5:1) both
  /// as small text on the mode's backgrounds *and* as a fill under a
  /// white/black label, across all six ramps. `theme/velm_contrast_test.dart`
  /// asserts it, so a ramp added later cannot quietly ship a failing accent.
  ///
  /// This also retired a real defect: the previous fixed accent (`#0E8F5E`)
  /// measured 4.0:1 on the light ground and failed that bar, which is why the
  /// simulations feature was full of `isDark ? accent : nearBlack` ternaries
  /// working around it.
  Color accent(bool dark) => dark ? s400 : s700;

  /// The second accent, for a chart series or a supporting surface. Read at
  /// graphical contrast (3:1), never used for small text.
  Color accentSecondary(bool dark) => dark ? s200 : s500;

  /// Page ground. Dark stays pure black in every theme — the OLED decision
  /// predates themes and switching palette is no reason to start lighting
  /// pixels that were deliberately off.
  Color background(bool dark) =>
      dark ? const Color(0xFF000000) : Color.lerp(s50, s100, 0.6)!;

  /// A raised card. One step *toward* the light in each mode, so a card reads
  /// as lifted off the page rather than drawn on it.
  /// A raised card. One step *toward* the light in light mode; in dark, one
  /// step further *into* the black.
  ///
  /// The dark surface is s950 pulled a quarter of the way to black rather than
  /// s950 itself. Raw s950 is lighter than the flat `#121212` it replaced, and
  /// against it the fixed neutral secondary text fell to 4.36:1 on Casal —
  /// under AA. Tinted, but not at the cost of the text on top of it.
  /// A raised card, and in light mode it carries the theme rather than being
  /// bleached out of it.
  ///
  /// It was `s50` pulled 60% to white, which left the card near-neutral while
  /// the page held all the colour — the exact inverse of dark mode, where the
  /// page is a neutral extreme (pure black) and the tint lives in the card.
  /// Now both modes read the same way: page toward the extreme, card stepped
  /// off it into the theme.
  Color surface(bool dark) =>
      dark ? Color.lerp(s950, const Color(0xFF000000), 0.25)! : s50;

  Color divider(bool dark) => dark ? s900 : s200;

  /// Categorical chart colours, separated by *lightness* rather than hue,
  /// because a themed chart is monochromatic by construction.
  ///
  /// In light mode all three sit at 600 or deeper. That is not a preference:
  /// on the palest ramps (Yellow Metal, Old Rose) every step above 600 falls
  /// under the 3:1 graphics floor against their own near-white page and the
  /// band reads as a smudge. The first attempt used 400, then 500, and
  /// `velm_contrast_test.dart` rejected both — which is the whole reason it
  /// asserts against the page and not just band-to-band.
  ///
  /// Packing three bands into the deep half of one ramp costs separation, so
  /// they clear a 1.5:1 band-to-band ratio rather than a comfortable one. That
  /// is the honest trade for a monochrome palette, and it is why the flow
  /// diagram also leans on position and labelling, not colour alone.
  Color chartDeep(bool dark) => dark ? s200 : s950;
  Color chartMid(bool dark) => dark ? s400 : s800;
  Color chartLight(bool dark) => dark ? s600 : s600;

  /// The dashboard's filled cards: the hero (safe-to-spend) and the smaller
  /// balance tiles beside it.
  ///
  /// These were fixed mint and fixed blue constants, so on any theme but the
  /// default the two largest, most-looked-at shapes on the home screen stayed
  /// the old palette while everything around them moved. They carry no
  /// categorical meaning — unlike the category colours, which stay fixed
  /// because "purple is the mortgage" is identity, not decoration.
  Color heroSurface(bool dark) => dark ? s700 : s300;
  Color tileSurface(bool dark) => dark ? s800 : s200;

  /// Text on either of the above. Verified against every ramp at 5.4:1 or
  /// better in the contrast suite.
  Color onCard(bool dark) => dark ? s50 : s950;

  /// Ramps whose bands are inherently tighter than the rest.
  ///
  /// Stone is achromatic, so its steps separate only by lightness and have
  /// less of it to spend than any coloured ramp. Three bands drawn from it
  /// land at 1.30 apart where the chromatic ramps clear 1.55. That is a real
  /// property of choosing a grey theme, named here so the contrast suite can
  /// hold every other theme to the higher bar instead of lowering it for all
  /// six to accommodate one.
  static const Set<VelmTheme> tightRamps = {VelmTheme.stone};
}

const Map<VelmTheme, VelmRamp> _ramps = {
  VelmTheme.acapulco: VelmRamp(
    s50: Color(0xFFF4F9F7),
    s100: Color(0xFFDAEDE6),
    s200: Color(0xFFB6D9CD),
    s300: Color(0xFF80BAA8),
    s400: Color(0xFF60A18F),
    s500: Color(0xFF468675),
    s600: Color(0xFF376A5E),
    s700: Color(0xFF2F564D),
    s800: Color(0xFF294640),
    s900: Color(0xFF253C37),
    s950: Color(0xFF11221F),
  ),
  VelmTheme.casal: VelmRamp(
    s50: Color(0xFFF0FBFB),
    s100: Color(0xFFD8F3F5),
    s200: Color(0xFFB6E6EB),
    s300: Color(0xFF84D3DC),
    s400: Color(0xFF4BB6C5),
    s500: Color(0xFF2F9AAB),
    s600: Color(0xFF2A7D90),
    s700: Color(0xFF286676),
    s800: Color(0xFF285562),
    s900: Color(0xFF254854),
    s950: Color(0xFF142E38),
  ),
  VelmTheme.yellowMetal: VelmRamp(
    s50: Color(0xFFF8F8EE),
    s100: Color(0xFFEDECD5),
    s200: Color(0xFFDDDBAE),
    s300: Color(0xFFCAC47F),
    s400: Color(0xFFB8AE5A),
    s500: Color(0xFFA69A48),
    s600: Color(0xFF8C7D3B),
    s700: Color(0xFF746433),
    s800: Color(0xFF5D4F2E),
    s900: Color(0xFF51452B),
    s950: Color(0xFF2E2515),
  ),
  VelmTheme.oldRose: VelmRamp(
    s50: Color(0xFFFBF5F5),
    s100: Color(0xFFF7EDEC),
    s200: Color(0xFFEFDCDC),
    s300: Color(0xFFE3BEBE),
    s400: Color(0xFFD29A9B),
    s500: Color(0xFFC27D80),
    s600: Color(0xFFA7575E),
    s700: Color(0xFF8B454D),
    s800: Color(0xFF753C44),
    s900: Color(0xFF65363E),
    s950: Color(0xFF371A1E),
  ),
  VelmTheme.wedgewood: VelmRamp(
    s50: Color(0xFFF5F7FA),
    s100: Color(0xFFEAEFF4),
    s200: Color(0xFFCFDCE8),
    s300: Color(0xFFA5BFD4),
    s400: Color(0xFF759DBB),
    s500: Color(0xFF4E7898),
    s600: Color(0xFF416788),
    s700: Color(0xFF35536F),
    s800: Color(0xFF2F475D),
    s900: Color(0xFF2B3D4F),
    s950: Color(0xFF1D2834),
  ),
  VelmTheme.stone: VelmRamp(
    s50: Color(0xFFFAFAF9),
    s100: Color(0xFFF5F5F4),
    s200: Color(0xFFE7E5E4),
    s300: Color(0xFFD6D3D1),
    s400: Color(0xFFA6A09B),
    s500: Color(0xFF79716B),
    s600: Color(0xFF57534D),
    s700: Color(0xFF44403B),
    s800: Color(0xFF292524),
    s900: Color(0xFF1C1917),
    s950: Color(0xFF0C0A09),
  ),
};
