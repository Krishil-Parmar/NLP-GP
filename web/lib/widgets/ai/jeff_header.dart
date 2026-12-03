import 'package:flutter/material.dart';
import 'package:flutter_animate/flutter_animate.dart';
import 'package:lucide_icons/lucide_icons.dart';
import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';

class JeffHeader extends StatelessWidget {
  const JeffHeader({super.key});

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final colors = context.velmColors;

    return SafeArea(
      bottom: false,
      child: Container(
        height: 56,
        padding: const EdgeInsets.symmetric(horizontal: 20),
        child: Row(
          children: [
            Container(
              width: 40,
              height: 40,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: isDark ? Colors.white : Colors.black,
                boxShadow: [
                  BoxShadow(
                    color: colors.accentPrimary.withValues(alpha: 0.25),
                    blurRadius: 16,
                    spreadRadius: 2,
                  ),
                ],
              ),
              child: Icon(
                LucideIcons.compass,
                size: 20,
                color: isDark ? Colors.black : Colors.white,
              ),
            )
                .animate(onPlay: (c) => c.repeat(reverse: true))
                .scaleXY(
                  begin: 1.0,
                  end: 1.06,
                  duration: 2000.ms,
                  curve: Curves.easeInOut,
                ),
            const SizedBox(width: 12),
            Text(
              'Jeff',
              style: AppTypography.sectionHeader24.copyWith(
                fontWeight: FontWeight.w700,
                color: colors.textPrimary,
                fontSize: 26,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
