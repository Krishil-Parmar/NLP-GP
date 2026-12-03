import 'package:flutter/material.dart';
import 'package:flutter_animate/flutter_animate.dart';
import '../../theme/app_colors.dart';

class TypingIndicator extends StatelessWidget {
  const TypingIndicator({super.key});

  @override
  Widget build(BuildContext context) {
    final colors = context.velmColors;
    final dotColor = colors.textPrimary.withValues(alpha: 0.35);

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 20),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: List.generate(3, (index) {
          return Padding(
            padding: EdgeInsets.only(left: index > 0 ? 6 : 0),
            child: Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: dotColor,
              ),
            )
                .animate(onPlay: (c) => c.repeat(reverse: true))
                .scaleXY(
                  begin: 1.0,
                  end: 1.4,
                  duration: 500.ms,
                  delay: (index * 150).ms,
                  curve: Curves.easeInOut,
                )
                .fade(
                  begin: 0.4,
                  end: 1.0,
                  duration: 500.ms,
                  delay: (index * 150).ms,
                  curve: Curves.easeInOut,
                ),
          );
        }),
      ),
    );
  }
}
