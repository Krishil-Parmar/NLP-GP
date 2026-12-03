import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

/// The look of the figure chat screen: a flat grey ground, ink, and three
/// Bauhaus primaries. Figures sit straight on the ground, never in a card.
abstract final class FigureColors {
  static const ground = Color(0xFFECEDEF);
  static const track = Color(0xFFD9DADF);
  static const rule = Color(0xFFC9CBD1);
  static const ink = Color(0xFF121212);
  static const body = Color(0xFF2A2B30);
  static const muted = Color(0xFF4E5058);
  static const red = Color(0xFFE63B2E);
  static const blue = Color(0xFF2340E6);
  static const yellow = Color(0xFFFFC53D);
  static const white = Color(0xFFFFFFFF);
  static const overText = Color(0xFFC42B1F);

  /// Fill order for the parts of one bar, biggest part first.
  static const parts = [red, blue, yellow, ink];
}

/// Archivo is bundled as a variable font (assets/fonts/Archivo.ttf) because
/// the display type uses its width axis, which google_fonts does not serve.
abstract final class FigureType {
  static const family = 'Archivo';

  /// Wide and heavy: the wordmark, verdicts and headline numbers.
  static TextStyle display(double size, {Color color = FigureColors.ink}) =>
      TextStyle(
        fontFamily: family,
        fontSize: size,
        fontWeight: FontWeight.w800,
        fontVariations: const [
          FontVariation('wght', 800),
          FontVariation('wdth', 125),
        ],
        letterSpacing: -0.035 * size,
        height: 1.0,
        color: color,
      );

  static TextStyle text(
    double size, {
    FontWeight weight = FontWeight.w400,
    Color color = FigureColors.ink,
    double height = 1.4,
  }) =>
      TextStyle(
        fontFamily: family,
        fontSize: size,
        fontWeight: weight,
        fontVariations: [FontVariation('wght', weight.value.toDouble())],
        height: height,
        color: color,
      );
}

final NumberFormat _money2 = NumberFormat.currency(locale: 'en_AU', symbol: r'$');
final NumberFormat _money0 = NumberFormat.currency(
  locale: 'en_AU',
  symbol: r'$',
  decimalDigits: 0,
);

/// $1,234.50, or $1,235 when [whole].
String money(double value, {bool whole = false}) =>
    (whole ? _money0 : _money2).format(value);

const _months = [
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
];
const _weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

String monthShort(DateTime d) => _months[d.month - 1];
String monthYear(DateTime d) => '${_months[d.month - 1]} ${d.year}';
String weekdayDay(DateTime d) => '${_weekdays[d.weekday - 1]} ${d.day}';
