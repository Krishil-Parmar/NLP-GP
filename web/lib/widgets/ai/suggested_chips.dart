import 'package:flutter/material.dart';
import 'package:lucide_icons/lucide_icons.dart';
import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';
import '../tap_scale.dart';

class SuggestedChips extends StatelessWidget {
  const SuggestedChips({super.key, required this.onChipTap});

  final ValueChanged<String> onChipTap;

  // Every chip must be a question Jeff can actually answer.
  //
  // "How can I start Investing" used to be the first one, and ADR 021 made it
  // unanswerable: recommending an investment is personal advice under the
  // Corporations Act, which needs a licence Velm does not hold, so the prompt
  // now requires a refusal. Offering someone a question and then declining it
  // is a bad first interaction — worse than not offering it.
  //
  // "Where did my money go" replaces it: the most common real question, and
  // the one the new cashflow tool answers best.
  static const _chips = [
    _ChipData('Where did my money go?', LucideIcons.lineChart),
    _ChipData('I cannot SAVE!!', LucideIcons.annoyed),
    _ChipData('I burned \$200 on Sneakers', LucideIcons.laugh),
  ];

  @override
  Widget build(BuildContext context) {
    final colors = context.velmColors;

    return ScrollConfiguration(
      behavior: ScrollConfiguration.of(context).copyWith(scrollbars: false),
      child: SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      padding: const EdgeInsets.symmetric(horizontal: 20),
      child: Row(
        children: [
          for (int i = 0; i < _chips.length; i++) ...[
            if (i > 0) const SizedBox(width: 8),
            TapScale(
                  onTap: () => onChipTap(_chips[i].label),
                  child: Container(
                    height: 36,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    decoration: BoxDecoration(
                      color: colors.surface.withValues(alpha: 0.9),
                      borderRadius: BorderRadius.circular(100),
                      border: Border.all(
                        color: colors.divider.withValues(alpha: 0.6),
                      ),
                      boxShadow: [
                        BoxShadow(
                          color: colors.accentPrimary.withValues(alpha: 0.04),
                          blurRadius: 8,
                          offset: const Offset(0, 2),
                        ),
                      ],
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          _chips[i].icon,
                          size: 14,
                          color: colors.accentSecondary,
                        ),
                        const SizedBox(width: 6),
                        Text(
                          _chips[i].label,
                          style: AppTypography.caption13.copyWith(
                            color: colors.textPrimary,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
          ],
        ],
      ),
    ),
    );
  }
}

class _ChipData {
  const _ChipData(this.label, this.icon);
  final String label;
  final IconData icon;
}
