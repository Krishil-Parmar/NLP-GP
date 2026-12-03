import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import '../../services/money_format.dart';
import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';
import 'jeff_rich.dart';

/// Jeff's inline chart — **transparent** (no card), sized to sit comfortably in
/// the chat. A bar chart for category breakdowns, a line for month-over-month
/// trends. Colours stay in Jeff's green family so it belongs to his surface.
class JeffChart extends StatelessWidget {
  const JeffChart({super.key, required this.spec});

  final JeffChartSpec spec;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final colors = context.velmColors;
    // Green family (matches the ambient mesh), not the app's purple accent.
    final accent =
        isDark ? AppColors.cardGreenLightBg : AppColors.cardGreenDarkBg;

    return Padding(
      padding: const EdgeInsets.only(top: 12, bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if ((spec.title ?? '').isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 14),
              child: Text(
                spec.title!,
                style: AppTypography.caption13.copyWith(
                  color: colors.textSecondary,
                  letterSpacing: 0.2,
                ),
              ),
            ),
          SizedBox(
            height: 168,
            child: spec.isLine
                ? _LineChart(data: spec.data, accent: accent, colors: colors)
                : _BarChart(data: spec.data, accent: accent, colors: colors),
          ),
        ],
      ),
    );
  }
}

// ── Bar: custom, for full control of the transparent look + value labels ──
class _BarChart extends StatelessWidget {
  const _BarChart({
    required this.data,
    required this.accent,
    required this.colors,
  });

  final List<JeffChartPoint> data;
  final Color accent;
  final AppColorScheme colors;

  static const _track = 116.0; // bar track height; value + label sit outside it

  @override
  Widget build(BuildContext context) {
    final maxV = data.fold<double>(
      0.0001,
      (m, d) => d.value > m ? d.value : m,
    );
    return Row(
      crossAxisAlignment: CrossAxisAlignment.end,
      children: [
        for (int i = 0; i < data.length; i++)
          Expanded(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  formatMoneyCompact(data[i].value),
                  maxLines: 1,
                  overflow: TextOverflow.visible,
                  style: AppTypography.caption11.copyWith(
                    color: colors.textPrimary,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 6),
                SizedBox(
                  height: _track,
                  child: Align(
                    alignment: Alignment.bottomCenter,
                    child: TweenAnimationBuilder<double>(
                      tween: Tween(begin: 0, end: (data[i].value / maxV)),
                      duration: Duration(milliseconds: 420 + i * 90),
                      curve: Curves.easeOutCubic,
                      builder: (_, t, __) => Container(
                        width: 30,
                        height: (_track * t).clamp(3.0, _track),
                        decoration: BoxDecoration(
                          gradient: LinearGradient(
                            begin: Alignment.topCenter,
                            end: Alignment.bottomCenter,
                            colors: [
                              accent,
                              accent.withValues(alpha: 0.55),
                            ],
                          ),
                          borderRadius: const BorderRadius.vertical(
                            top: Radius.circular(8),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  data[i].label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  textAlign: TextAlign.center,
                  style: AppTypography.caption11.copyWith(
                    color: colors.textSecondary,
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

// ── Line: fl_chart, for a smooth trend with a soft area fill ──
class _LineChart extends StatelessWidget {
  const _LineChart({
    required this.data,
    required this.accent,
    required this.colors,
  });

  final List<JeffChartPoint> data;
  final Color accent;
  final AppColorScheme colors;

  @override
  Widget build(BuildContext context) {
    final values = data.map((d) => d.value).toList();
    final maxV = values.fold<double>(0, (m, v) => v > m ? v : m);
    final minV = values.fold<double>(values.first, (m, v) => v < m ? v : m);
    // Pad the range so the line never hugs the top/bottom edge.
    final span = (maxV - minV).abs();
    final pad = span < 1 ? (maxV.abs() * 0.15 + 1) : span * 0.2;

    return Padding(
      padding: const EdgeInsets.only(top: 14),
      child: LineChart(
        LineChartData(
          gridData: const FlGridData(show: false),
          borderData: FlBorderData(show: false),
          minY: minV - pad,
          maxY: maxV + pad,
          lineTouchData: const LineTouchData(enabled: false),
          titlesData: FlTitlesData(
            leftTitles: const AxisTitles(
              sideTitles: SideTitles(showTitles: false),
            ),
            rightTitles: const AxisTitles(
              sideTitles: SideTitles(showTitles: false),
            ),
            topTitles: const AxisTitles(
              sideTitles: SideTitles(showTitles: false),
            ),
            bottomTitles: AxisTitles(
              sideTitles: SideTitles(
                showTitles: true,
                reservedSize: 26,
                interval: 1,
                getTitlesWidget: (value, meta) {
                  final i = value.round();
                  if (i < 0 || i >= data.length) return const SizedBox.shrink();
                  return Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      data[i].label,
                      style: AppTypography.caption11.copyWith(
                        color: colors.textSecondary,
                      ),
                    ),
                  );
                },
              ),
            ),
          ),
          lineBarsData: [
            LineChartBarData(
              spots: [
                for (int i = 0; i < data.length; i++)
                  FlSpot(i.toDouble(), data[i].value),
              ],
              isCurved: true,
              curveSmoothness: 0.28,
              color: accent,
              barWidth: 3,
              dotData: FlDotData(
                show: true,
                getDotPainter: (spot, _, __, ___) => FlDotCirclePainter(
                  radius: 3.5,
                  color: accent,
                  strokeWidth: 0,
                ),
              ),
              belowBarData: BarAreaData(
                show: true,
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [
                    accent.withValues(alpha: 0.28),
                    accent.withValues(alpha: 0.0),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
