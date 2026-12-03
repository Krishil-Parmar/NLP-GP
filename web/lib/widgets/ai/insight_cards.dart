import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:lucide_icons/lucide_icons.dart';

import '../../models/jeff_insight.dart';
import '../../providers/jeff_insights_provider.dart';
import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';
import '../tap_scale.dart';

/// Horizontal strip of Jeff's proactive insight cards, shown while the
/// conversation is fresh (same lifecycle as the suggested chips). Tapping a
/// card asks Jeff about it (and marks it acted); the ✕ dismisses it. Cards
/// wear the app's green→blue gradient family so the strip reads as part of
/// the existing theme, not a new surface.
class InsightCards extends ConsumerWidget {
  const InsightCards({
    super.key,
    required this.onAskJeff,
    this.padding = const EdgeInsets.symmetric(horizontal: 20),
  });

  /// Called with the chat message to send when a card is tapped.
  final ValueChanged<String> onAskJeff;

  /// Outer padding for the strip — zero when a parent list already pads.
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final insights = ref.watch(jeffInsightsProvider).valueOrNull ?? const [];
    if (insights.isEmpty) return const SizedBox.shrink();

    return SizedBox(
      height: 132,
      child: ScrollConfiguration(
        behavior: ScrollConfiguration.of(context).copyWith(scrollbars: false),
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          padding: padding,
          itemCount: insights.length,
          separatorBuilder: (_, _) => const SizedBox(width: 10),
          itemBuilder: (context, index) {
            final insight = insights[index];
            return _InsightCard(
              insight: insight,
              onTap: () {
                ref.read(jeffInsightsProvider.notifier).markActed(insight.id);
                onAskJeff(insight.chatPrompt);
              },
              onDismiss: () =>
                  ref.read(jeffInsightsProvider.notifier).dismiss(insight.id),
            );
          },
        ),
      ),
    );
  }
}

class _InsightCard extends StatelessWidget {
  const _InsightCard({
    required this.insight,
    required this.onTap,
    required this.onDismiss,
  });

  final JeffInsight insight;
  final VoidCallback onTap;
  final VoidCallback onDismiss;

  static const _icons = <String, IconData>{
    'over': LucideIcons.flame,
    'breach_imminent': LucideIcons.trendingUp,
    'sub_creep': LucideIcons.arrowUpCircle,
    'bill_ahead': LucideIcons.calendarClock,
    'dup_charge': LucideIcons.copy,
    'sts_risk': LucideIcons.alertTriangle,
    'anomaly': LucideIcons.searchX,
    'win': LucideIcons.partyPopper,
  };

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final width = MediaQuery.sizeOf(context).width * 0.76;

    // The app's card palette: the green family blending into the blue family
    // (same tokens the home cards use), softened in dark mode.
    final gradient = LinearGradient(
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
      colors: isDark
          ? [AppColors.cardGreenDarkBg, AppColors.cardBlueDarkBg.withValues(alpha: 0.85)]
          : [AppColors.cardGreenLightBg, AppColors.cardBlueLightBg],
    );
    final ink = isDark ? Colors.white : AppColors.cardGreenText;

    return TapScale(
      onTap: onTap,
      child: Container(
        width: width,
        padding: const EdgeInsets.fromLTRB(16, 12, 8, 12),
        decoration: BoxDecoration(
          gradient: gradient,
          borderRadius: BorderRadius.circular(24),
          border: Border.all(color: Colors.white.withValues(alpha: isDark ? 0.10 : 0.45)),
          boxShadow: [
            BoxShadow(
              color: AppColors.cardGreenDarkBg.withValues(alpha: isDark ? 0.25 : 0.18),
              blurRadius: 14,
              offset: const Offset(0, 6),
            ),
          ],
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Container(
                  width: 26,
                  height: 26,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: Colors.white.withValues(alpha: isDark ? 0.14 : 0.42),
                  ),
                  child: Icon(
                    _icons[insight.type] ?? LucideIcons.sparkles,
                    size: 14,
                    color: ink,
                  ),
                ),
                const SizedBox(width: 8),
                Text(
                  insight.title.toUpperCase(),
                  style: AppTypography.caption11.copyWith(
                    color: ink.withValues(alpha: 0.75),
                    letterSpacing: 0.8,
                  ),
                ),
                const Spacer(),
                // Dismiss — kept inside the card so the strip stays one row.
                TapScale(
                  onTap: onDismiss,
                  child: Padding(
                    padding: const EdgeInsets.all(6),
                    child: Icon(
                      LucideIcons.x,
                      size: 15,
                      color: ink.withValues(alpha: 0.55),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Expanded(
              child: Text(
                insight.body,
                maxLines: 3,
                overflow: TextOverflow.ellipsis,
                style: AppTypography.body14Semi.copyWith(color: ink, height: 1.25),
              ),
            ),
            Align(
              alignment: Alignment.bottomRight,
              child: Padding(
                padding: const EdgeInsets.only(right: 8),
                child: Text(
                  'Ask Jeff →',
                  style: AppTypography.caption11.copyWith(
                    color: ink.withValues(alpha: 0.65),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
