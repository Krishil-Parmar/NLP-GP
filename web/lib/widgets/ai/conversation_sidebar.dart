import 'package:flutter/material.dart';
import 'package:lucide_icons/lucide_icons.dart';

import '../../models/conversation.dart';
import '../../theme/app_colors.dart';
import '../../theme/app_typography.dart';

/// The saved-conversation list (ADR 021).
///
/// Rendered as a permanent panel from `expanded` up, and inside a sheet below
/// that. One widget for both so the two cannot drift — the only difference is
/// what wraps it.
///
/// Five is the cap, and the count is shown rather than hidden. A limit the user
/// discovers by hitting it is a limit that feels like a bug; a limit they can
/// see is just how the product works.
class ConversationSidebar extends StatelessWidget {
  const ConversationSidebar({
    super.key,
    required this.conversations,
    required this.activeId,
    required this.maxConversations,
    required this.onSelect,
    required this.onNew,
    required this.onDelete,
    this.isLoading = false,
  });

  final List<Conversation> conversations;
  final String? activeId;
  final int maxConversations;
  final ValueChanged<Conversation> onSelect;
  final VoidCallback onNew;
  final ValueChanged<Conversation> onDelete;
  final bool isLoading;

  @override
  Widget build(BuildContext context) {
    final colors = context.velmColors;
    final atCap = conversations.length >= maxConversations;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 20, 12, 12),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  'Chats',
                  style: AppTypography.sectionHeader18.copyWith(
                    color: colors.textPrimary,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              Text(
                '${conversations.length}/$maxConversations',
                style: AppTypography.caption12.copyWith(
                  color: colors.textSecondary,
                  // Digits in a counter that changes should not shift the
                  // label beside them.
                  fontFeatures: const [FontFeature.tabularFigures()],
                ),
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
          child: _NewChatButton(
            colors: colors,
            // At the cap this is disabled rather than hidden, with the reason
            // in a tooltip: a control that vanishes leaves the user wondering
            // where it went, and the answer ("delete one") is not guessable.
            enabled: !atCap,
            onTap: onNew,
          ),
        ),
        if (isLoading)
          const Expanded(child: Center(child: CircularProgressIndicator.adaptive()))
        else if (conversations.isEmpty)
          Expanded(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              child: Center(
                child: Text(
                  'Saved chats show up here.',
                  textAlign: TextAlign.center,
                  style: AppTypography.body15.copyWith(color: colors.textSecondary),
                ),
              ),
            ),
          )
        else
          Expanded(
            child: ListView.builder(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              itemCount: conversations.length,
              itemBuilder: (context, i) => _ConversationTile(
                conversation: conversations[i],
                isActive: conversations[i].id == activeId,
                colors: colors,
                onTap: () => onSelect(conversations[i]),
                onDelete: () => onDelete(conversations[i]),
              ),
            ),
          ),
      ],
    );
  }
}

class _NewChatButton extends StatelessWidget {
  const _NewChatButton({
    required this.colors,
    required this.enabled,
    required this.onTap,
  });

  final AppColorScheme colors;
  final bool enabled;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final button = Material(
      color: enabled
          ? colors.accentPrimary.withValues(alpha: 0.12)
          : colors.divider.withValues(alpha: 0.3),
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        onTap: enabled ? onTap : null,
        borderRadius: BorderRadius.circular(12),
        child: Container(
          // 44pt minimum touch target at every breakpoint — this panel shows on
          // an iPad, which is a touch device with a lot of width.
          constraints: const BoxConstraints(minHeight: 44),
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: Row(
            children: [
              Icon(
                LucideIcons.plus,
                size: 18,
                color: enabled ? colors.accentPrimary : colors.textSecondary,
              ),
              const SizedBox(width: 8),
              Text(
                'New chat',
                style: AppTypography.body15.copyWith(
                  color: enabled ? colors.accentPrimary : colors.textSecondary,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
        ),
      ),
    );
    if (enabled) return button;
    return Tooltip(
      message: 'Delete a chat to start a new one',
      child: button,
    );
  }
}

class _ConversationTile extends StatelessWidget {
  const _ConversationTile({
    required this.conversation,
    required this.isActive,
    required this.colors,
    required this.onTap,
    required this.onDelete,
  });

  final Conversation conversation;
  final bool isActive;
  final AppColorScheme colors;
  final VoidCallback onTap;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 2),
      child: Material(
        color: isActive
            ? colors.accentPrimary.withValues(alpha: 0.10)
            : Colors.transparent,
        borderRadius: BorderRadius.circular(10),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(10),
          child: Container(
            constraints: const BoxConstraints(minHeight: 44),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    conversation.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: AppTypography.body15.copyWith(
                      color: isActive ? colors.accentPrimary : colors.textPrimary,
                      fontWeight: isActive ? FontWeight.w600 : FontWeight.w500,
                    ),
                  ),
                ),
                const SizedBox(width: 4),
                // Always present, never hover-only: this panel shows on an iPad,
                // where there is no hover to reveal it.
                IconButton(
                  onPressed: onDelete,
                  icon: const Icon(LucideIcons.trash2, size: 15),
                  color: colors.textSecondary,
                  visualDensity: VisualDensity.compact,
                  constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
                  padding: EdgeInsets.zero,
                  tooltip: 'Delete chat',
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
