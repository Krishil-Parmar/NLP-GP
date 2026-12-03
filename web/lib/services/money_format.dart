import 'package:intl/intl.dart';

/// One shared money formatter so no widget hardcodes 'A$' / '$' literals.
/// Currency codes come off the wire (accounts / safe-to-spend); symbols are
/// derived here in one place.
String currencySymbol(String currency) => switch (currency.toUpperCase()) {
      'AUD' || '' => 'A\$',
      'USD' => '\$',
      'NZD' => 'NZ\$',
      _ => '$currency ',
    };

final NumberFormat _twoDp = NumberFormat('#,##0.00');
final NumberFormat _zeroDp = NumberFormat('#,##0');

/// `A$1,234.56` (or `A$1,235` with [decimals] = 0).
String formatMoney(double amount, {String currency = 'AUD', int decimals = 2}) {
  final f = decimals == 0 ? _zeroDp : _twoDp;
  return '${currencySymbol(currency)}${f.format(amount)}';
}

/// Compact form for chart axes / donut centers: `A$2.1k`, `A$980`.
String formatMoneyCompact(double amount, {String currency = 'AUD'}) {
  final sym = currencySymbol(currency);
  final abs = amount.abs();
  final sign = amount < 0 ? '-' : '';
  if (abs >= 1000000) {
    return '$sign$sym${(abs / 1000000).toStringAsFixed(1)}m';
  }
  if (abs >= 1000) {
    return '$sign$sym${(abs / 1000).toStringAsFixed(1)}k';
  }
  return '$sign$sym${_zeroDp.format(abs)}';
}
