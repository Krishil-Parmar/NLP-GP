import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:lucide_icons/lucide_icons.dart';
import '../../services/haptics.dart';
import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';

/// Raised by Enter (without Shift) in the composer.
class _SendIntent extends Intent {
  const _SendIntent();
}

class ChatInput extends StatelessWidget {
  const ChatInput({
    super.key,
    required this.controller,
    required this.onSend,
    required this.hasText,
  });

  final TextEditingController controller;
  final VoidCallback onSend;
  final bool hasText;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final colors = context.velmColors;

    return Container(
      margin: const EdgeInsets.symmetric(horizontal: 20),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(26),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: isDark ? 0.3 : 0.06),
            blurRadius: 24,
            offset: const Offset(0, 4),
          ),
          BoxShadow(
            color: colors.accentPrimary.withValues(alpha: 0.05),
            blurRadius: 20,
            spreadRadius: 1,
          ),
        ],
      ),
      child: Container(
        padding: const EdgeInsets.fromLTRB(18, 6, 6, 6),
        decoration: BoxDecoration(
          color: colors.surface,
          borderRadius: BorderRadius.circular(26),
          border: Border.all(
            color: colors.divider.withValues(alpha: 0.5),
          ),
        ),
        child: Row(
          children: [
            Expanded(
              // Enter sends, Shift+Enter starts a line. On a phone there is no
              // Shift and `onSubmitted` already did the job; on an iPad with a
              // keyboard, on the web and on desktop this is the behaviour every
              // chat app has, and without it Enter inserts a newline into a box
              // that is one line tall.
              child: Shortcuts(
                shortcuts: <ShortcutActivator, Intent>{
                  const SingleActivator(LogicalKeyboardKey.enter):
                      const _SendIntent(),
                  const SingleActivator(LogicalKeyboardKey.numpadEnter):
                      const _SendIntent(),
                  // Declared explicitly so the multiline default wins over the
                  // binding above rather than racing it.
                  const SingleActivator(LogicalKeyboardKey.enter, shift: true):
                      const DoNothingAndStopPropagationIntent(),
                },
                child: Actions(
                  actions: <Type, Action<Intent>>{
                    _SendIntent: CallbackAction<_SendIntent>(
                      onInvoke: (_) {
                        if (hasText) onSend();
                        return null;
                      },
                    ),
                  },
                  child: TextField(
                controller: controller,
                // Grows to a few lines for a longer question, then scrolls.
                // A single-line box makes people send half a thought.
                minLines: 1,
                maxLines: 5,
                keyboardType: TextInputType.multiline,
                textInputAction: TextInputAction.newline,
                style: AppTypography.body15.copyWith(
                  color: colors.textPrimary,
                ),
                decoration: InputDecoration(
                  hintText: 'Ask anything...',
                  hintStyle: AppTypography.body15.copyWith(
                    color: colors.textSecondary.withValues(alpha: 0.5),
                  ),
                  border: InputBorder.none,
                  isDense: true,
                  contentPadding: const EdgeInsets.symmetric(vertical: 10),
                ),
                onSubmitted: (_) {
                  if (hasText) onSend();
                },
                  ),
                ),
              ),
            ),
            const SizedBox(width: 8),
            // Send button
            GestureDetector(
              onTapDown: hasText ? (_) => Haptics.press() : null,
              onTap: hasText ? onSend : null,
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 250),
                curve: Curves.easeOutCubic,
                width: 36,
                height: 36,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: hasText
                      ? (isDark ? Colors.white : const Color(0xFF1E1E1E))
                      : colors.divider.withValues(alpha: 0.4),
                ),
                child: AnimatedOpacity(
                  duration: const Duration(milliseconds: 250),
                  curve: Curves.easeOut,
                  opacity: hasText ? 1.0 : 0.4,
                  child: AnimatedScale(
                    duration: const Duration(milliseconds: 250),
                    curve: Curves.easeOutCubic,
                    scale: hasText ? 1.0 : 0.9,
                    child: Icon(
                      LucideIcons.arrowUp,
                      size: 18,
                      color: hasText
                          ? (isDark ? Colors.black : Colors.white)
                          : colors.textSecondary,
                    ),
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
