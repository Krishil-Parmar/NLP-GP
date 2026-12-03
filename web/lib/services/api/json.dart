/// Serialization helpers shared by every API-backed model/DTO.
///
/// The backend serializes money as a JSON **string** (Python `Decimal`, never a
/// float — see packages/api-contracts) to preserve precision across the wire.
/// Parse it centrally so no screen ever does `double.parse` by hand.
library;

typedef JsonMap = Map<String, dynamic>;

/// Parse a wire money value (`Decimal`-as-string, or num, or null) to double
/// for display. Tolerant of all three shapes.
double parseMoney(Object? value) {
  if (value == null) return 0.0;
  if (value is num) return value.toDouble();
  return double.tryParse(value.toString()) ?? 0.0;
}

/// Parse an ISO-8601 timestamp string to DateTime (null-safe).
DateTime? parseTimestamp(Object? value) {
  if (value == null) return null;
  return DateTime.tryParse(value.toString());
}

/// Coerce a wire value to a non-null String, defaulting to empty.
String asString(Object? value) => value?.toString() ?? '';
