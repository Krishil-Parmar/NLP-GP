import 'package:flutter/material.dart';
import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';
import 'jeff_rich.dart';

/// Jeff's inline data table, **transparent** so it reads as part of the chat on
/// the mesh-gradient background rather than a heavy card. A left-aligned label
/// column, then one or more right-aligned value columns, separated by hairline
/// rules.
///
/// It drew exactly two columns until Jeff v4, while the prompt described
/// `columns` as a general array. A third column was accepted, parsed, and then
/// silently dropped on the floor. Spending against budget is the most useful
/// table this app can draw and it is precisely the one that needs three, so a
/// deeper Jeff hit that on his first worked answer.
/// Value columns are fixed-width and right-aligned so figures line up on the
/// decimal down the column. Expanded() would size each to its own content and
/// stagger them.
const double _valueColumnWidth = 92;

class JeffTable extends StatelessWidget {
  const JeffTable({super.key, required this.spec});

  final JeffTableSpec spec;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final colors = context.velmColors;
    final rule = colors.textPrimary.withValues(alpha: isDark ? 0.12 : 0.10);
    final muted = colors.textSecondary;

    return Padding(
      padding: const EdgeInsets.only(top: 10, bottom: 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if ((spec.title ?? '').isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Text(
                spec.title!,
                style: AppTypography.caption13.copyWith(
                  color: muted,
                  letterSpacing: 0.2,
                ),
              ),
            ),
          // Column headers — small, muted, spaced.
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    spec.columns[0].toUpperCase(),
                    style: AppTypography.caption11.copyWith(
                      color: muted.withValues(alpha: 0.7),
                      letterSpacing: 0.6,
                    ),
                  ),
                ),
                for (final header in spec.columns.skip(1))
                  Padding(
                    padding: const EdgeInsets.only(left: 12),
                    child: SizedBox(
                      width: _valueColumnWidth,
                      child: Text(
                        header.toUpperCase(),
                        textAlign: TextAlign.right,
                        style: AppTypography.caption11.copyWith(
                          color: muted.withValues(alpha: 0.7),
                          letterSpacing: 0.6,
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
          for (final row in spec.rows)
            DecoratedBox(
              decoration: BoxDecoration(
                border: Border(top: BorderSide(color: rule)),
              ),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 11),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        row[0],
                        style: AppTypography.body15Semi.copyWith(
                          color: colors.textPrimary,
                          fontSize: 16,
                        ),
                      ),
                    ),
                    // Driven by the HEADER count, not the row's: a short row
                    // leaves a blank cell instead of shifting every value one
                    // column left, which is the version that misreads as data.
                    for (var i = 1; i < spec.columns.length; i++)
                      Padding(
                        padding: const EdgeInsets.only(left: 12),
                        child: SizedBox(
                          width: _valueColumnWidth,
                          child: Text(
                            i < row.length ? row[i] : '',
                            textAlign: TextAlign.right,
                            style: AppTypography.body15Semi.copyWith(
                              color: colors.textPrimary,
                              fontSize: 16,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }
}
