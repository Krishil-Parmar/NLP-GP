import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:lucide_icons/lucide_icons.dart';

import '../models/chat_message.dart';
import '../models/conversation.dart';
import '../providers/ai_provider.dart';
import '../providers/conversations_provider.dart';
import '../providers/jeff_insights_provider.dart';
import '../repositories/ai_repository.dart';
import '../theme/app_colors.dart';
import '../theme/breakpoints.dart';
import '../widgets/adaptive_dialog.dart';
import '../widgets/ai/chat_input.dart';
import '../widgets/ai/chat_layout.dart';
import '../widgets/ai/conversation_sidebar.dart';
import '../widgets/ai/jeff_header.dart' show JeffHeader;
import '../widgets/ai/model_message.dart';
import '../widgets/ai/suggested_chips.dart';
import '../widgets/ai/user_message.dart';

/// Jeff's chat screen.
///
/// Two changes from the version that shipped (ADR 021):
///
///  * **It streams.** The reply arrives token by token instead of appearing
///    whole after a spinner, which is what makes a long planning answer usable
///    at all — the user starts reading in under a second rather than waiting a
///    minute for the whole thing.
///  * **It has more than one layout.** Everything below keyed off nothing but
///    the phone before: 20pt padding, no width cap, and on a desktop the
///    message column inherited the shell's content width and ran a line of
///    prose across 1300pt. Now it keys off `context.windowSize` like every
///    other screen, and the width freed at `expanded` goes to the saved
///    conversation list rather than to longer lines.
class AIScreen extends ConsumerStatefulWidget {
  const AIScreen({super.key});

  @override
  ConsumerState<AIScreen> createState() => _AIScreenState();
}

class _AIScreenState extends ConsumerState<AIScreen>
    with TickerProviderStateMixin, WidgetsBindingObserver {
  final List<ChatMessage> _messages = [];
  final _inputController = TextEditingController();
  final _scrollController = ScrollController();

  /// One key per user message, so the *question* of the current turn can be
  /// scrolled to the top of the viewport when its answer lands.
  final Map<String, GlobalKey> _turnKeys = {};

  /// The streamed reply's text, held outside `setState` so a token does not
  /// rebuild the whole list. `ModelMessage` listens to this directly.
  final ValueNotifier<String> _streamingText = ValueNotifier('');

  /// What Jeff is doing right now, if anything — "Checking your transactions…".
  final ValueNotifier<String?> _toolLabel = ValueNotifier(null);

  StreamSubscription<JeffEvent>? _turn;
  bool _isStreaming = false;
  bool _hasText = false;
  int _msgIdCounter = 0;
  String? _conversationId;
  final int _maxConversations = kDefaultMaxConversations;
  late final AnimationController _bgController;

  /// Raw keyboard height in logical points, read from the binding rather than
  /// MediaQuery: Scaffold zeroes `viewInsets` after applying the resize to its
  /// body, so a descendant reading it would never see the keyboard.
  double _keyboardHeight = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);

    _bgController = AnimationController(
      vsync: this,
      duration: const Duration(seconds: 30),
    )..repeat();

    _messages.add(
      ChatMessage(
        id: 'welcome',
        role: 'model',
        text:
            "Hey, I'm Jeff.\n\nYour money's\nbest friend\n(and worst critic).",
      ),
    );

    _inputController.addListener(() {
      final hasText = _inputController.text.trim().isNotEmpty;
      if (hasText != _hasText) setState(() => _hasText = hasText);
    });

    WidgetsBinding.instance.addPostFrameCallback(
      (_) => _consumePendingPrompt(),
    );
  }

  void _consumePendingPrompt() {
    if (!mounted) return;
    final prompt = ref.read(pendingJeffPromptProvider);
    if (prompt == null || prompt.trim().isEmpty) return;
    ref.read(pendingJeffPromptProvider.notifier).state = null;
    _handleSend(prompt);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _turn?.cancel();
    _inputController.dispose();
    _scrollController.dispose();
    _streamingText.dispose();
    _toolLabel.dispose();
    _bgController.dispose();
    super.dispose();
  }

  @override
  void didChangeMetrics() {
    final view =
        WidgetsBinding.instance.platformDispatcher.views.isEmpty
            ? null
            : WidgetsBinding.instance.platformDispatcher.views.first;
    if (view == null) return;
    final height = view.viewInsets.bottom / view.devicePixelRatio;
    if (height != _keyboardHeight) setState(() => _keyboardHeight = height);
  }

  GlobalKey _keyFor(String messageId) =>
      _turnKeys.putIfAbsent(messageId, () => GlobalKey());

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scrollController.hasClients) return;
      _scrollController.animateTo(
        _scrollController.position.maxScrollExtent,
        duration: const Duration(milliseconds: 300),
        curve: Curves.easeOut,
      );
    });
  }

  /// Bring the current turn's *question* to the top of the viewport so the
  /// START of a long answer is what you read, and it stays put, rather than the
  /// view yanking to the bottom and pushing the opening out of sight.
  void _revealQuestion(String userMessageId) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final ctx = _turnKeys[userMessageId]?.currentContext;
      if (ctx != null) {
        Scrollable.ensureVisible(
          ctx,
          alignment: 0.0,
          duration: const Duration(milliseconds: 350),
          curve: Curves.easeOutCubic,
        );
      } else if (_scrollController.hasClients) {
        _scrollController.animateTo(
          _scrollController.position.maxScrollExtent,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _handleSend(String text) async {
    final trimmed = text.trim();
    if (trimmed.isEmpty || _isStreaming) return;

    final history = List<ChatMessage>.of(_messages);
    final userMsg = ChatMessage(
      id: 'user_${_msgIdCounter++}',
      role: 'user',
      text: trimmed,
    );
    final modelMsg = ChatMessage(
      id: 'model_${_msgIdCounter++}',
      role: 'model',
      text: '',
    );

    _streamingText.value = '';
    _toolLabel.value = null;
    setState(() {
      _messages
        ..add(userMsg)
        ..add(modelMsg);
      _isStreaming = true;
      _inputController.clear();
      _hasText = false;
    });
    _scrollToBottom();

    // Save from the first turn of a fresh conversation, so a chat worth keeping
    // is already kept by the time the user realises it was.
    final isFirstTurn = _conversationId == null;

    _turn = ref
        .read(aiRepositoryProvider)
        .stream(
          message: trimmed,
          history: history,
          conversationId: _conversationId,
          save: isFirstTurn,
        )
        .listen(
          (event) {
            switch (event) {
              case JeffDelta(:final text):
                // No setState: the ValueNotifier drives one Text widget, so a
                // 2,000-token answer costs 2,000 tiny repaints of one subtree
                // instead of 2,000 rebuilds of the whole message list.
                _streamingText.value += text;
                _toolLabel.value = null;
              case JeffToolCall(:final name):
                _toolLabel.value = _toolLabelFor(name);
              case JeffDone(
                :final conversationId,
                :final title,
                :final notSaved,
              ):
                if (conversationId != null) {
                  _conversationId = conversationId;
                  ref
                      .read(conversationsProvider.notifier)
                      .upsert(
                        Conversation(
                          id: conversationId,
                          title: title ?? trimmed,
                          updatedAt: DateTime.now(),
                          messageCount: _messages.length,
                        ),
                      );
                }
                if (notSaved != null) _showNotSaved();
              case JeffError(:final text):
                _streamingText.value = text;
            }
          },
          onError: (_) {
            _streamingText.value =
                'Oof, my brain glitched \u{1F9E0}\n\nTry again in a sec.';
            _finishTurn(modelMsg, userMsg.id);
          },
          onDone: () => _finishTurn(modelMsg, userMsg.id),
        );
  }

  void _finishTurn(ChatMessage modelMsg, String userMessageId) {
    if (!mounted) return;
    setState(() {
      // Move the streamed text onto the message itself, so the list is the
      // single source of truth once the turn is over and the notifier is free
      // for the next one.
      modelMsg.text = _streamingText.value;
      _isStreaming = false;
    });
    _toolLabel.value = null;
    FocusManager.instance.primaryFocus?.unfocus();
    _revealQuestion(userMessageId);
  }

  /// Tool name → something a person would say.
  ///
  /// The server sends the tool's name and nothing else — arguments can carry
  /// the user's own figures and have no business in a progress line.
  static String _toolLabelFor(String name) => switch (name) {
    'get_month' || 'get_cashflow' => 'Pulling your numbers',
    'get_transactions' => 'Checking your transactions',
    'get_trend' || 'compare_periods' => 'Comparing periods',
    'get_recurring' => 'Checking your commitments',
    'project_cashflow' ||
    'simulate_plan' ||
    'simulate_spend' => 'Running the maths',
    'get_goals' => 'Checking your goals',
    'refresh_data' => 'Refreshing your bank data',
    'save_fact' => 'Making a note',
    _ => 'Working on it',
  };

  void _showNotSaved() {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          "You've got $_maxConversations saved chats, so this one isn't saved. "
          'Delete one to keep it.',
        ),
      ),
    );
  }

  Future<void> _startNewChat() async {
    _turn?.cancel();
    setState(() {
      _conversationId = null;
      _isStreaming = false;
      _messages
        ..clear()
        ..add(
          ChatMessage(
            id: 'welcome',
            role: 'model',
            text:
                "Hey, I'm Jeff.\n\nYour money's\nbest friend\n(and worst critic).",
          ),
        );
      _turnKeys.clear();
    });
    _streamingText.value = '';
  }

  Future<void> _openConversation(Conversation conversation) async {
    _turn?.cancel();
    setState(() => _isStreaming = false);
    try {
      final detail = await ref
          .read(aiRepositoryProvider)
          .getConversation(conversation.id);
      if (!mounted) return;
      setState(() {
        _conversationId = detail.id;
        _turnKeys.clear();
        _messages
          ..clear()
          ..addAll([
            for (final turn in detail.messages)
              ChatMessage(id: turn.id, role: turn.role, text: turn.text),
          ]);
      });
      _scrollToBottom();
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text("Couldn't open that chat.")));
    }
  }

  Future<void> _deleteConversation(Conversation conversation) async {
    await ref.read(conversationsProvider.notifier).remove(conversation.id);
    if (conversation.id == _conversationId) await _startNewChat();
  }

  void _openConversationSheet() {
    showVelmSheet(
      context: context,
      builder:
          (sheetContext) => SizedBox(
            height: 420,
            child: Consumer(
              builder: (context, ref, _) {
                final async = ref.watch(conversationsProvider);
                return ConversationSidebar(
                  conversations: async.value ?? const [],
                  activeId: _conversationId,
                  maxConversations: _maxConversations,
                  isLoading: async.isLoading,
                  onSelect: (c) {
                    Navigator.of(sheetContext).pop();
                    _openConversation(c);
                  },
                  onNew: () {
                    Navigator.of(sheetContext).pop();
                    _startNewChat();
                  },
                  onDelete: _deleteConversation,
                );
              },
            ),
          ),
    );
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(pendingJeffPromptProvider, (_, prompt) {
      if (prompt != null) _consumePendingPrompt();
    });

    final isDark = Theme.of(context).brightness == Brightness.dark;
    final colors = context.velmColors;

    // LayoutBuilder, not `context.windowSize`: inside the app shell this screen
    // does not get the window. See `ChatLayout.forWidth`.
    return LayoutBuilder(
      builder:
          (context, constraints) => _build(
            context,
            ChatLayout.forWidth(constraints.maxWidth),
            colors,
            isDark,
          ),
    );
  }

  Widget _build(
    BuildContext context,
    ChatLayout layout,
    AppColorScheme colors,
    bool isDark,
  ) {
    final chat = _ChatColumn(
      layout: layout,
      colors: colors,
      messages: _messages,
      keyFor: _keyFor,
      scrollController: _scrollController,
      streamingText: _streamingText,
      toolLabel: _toolLabel,
      isStreaming: _isStreaming,
      inputController: _inputController,
      hasText: _hasText,
      onSend: () => _handleSend(_inputController.text),
      onChipTap: _handleSend,
      bottomClearance: _bottomClearance(context),
      onOpenConversations: layout.showSidebar ? null : _openConversationSheet,
    );

    return GestureDetector(
      behavior: HitTestBehavior.translucent,
      onTap: () => FocusScope.of(context).unfocus(),
      child: Stack(
        fit: StackFit.expand,
        children: [
          IgnorePointer(
            child: _AnimatedMeshBackground(
              animation: _bgController,
              isDark: isDark,
              colors: colors,
            ),
          ),
          if (!layout.showSidebar)
            chat
          else
            Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SizedBox(
                  width: layout.sidebarWidth,
                  child: Consumer(
                    builder: (context, ref, _) {
                      final async = ref.watch(conversationsProvider);
                      return ConversationSidebar(
                        conversations: async.value ?? const [],
                        activeId: _conversationId,
                        maxConversations: _maxConversations,
                        isLoading: async.isLoading,
                        onSelect: _openConversation,
                        onNew: _startNewChat,
                        onDelete: _deleteConversation,
                      );
                    },
                  ),
                ),
                VerticalDivider(
                  width: 1,
                  thickness: 1,
                  color: colors.divider.withValues(alpha: 0.6),
                ),
                Expanded(child: chat),
              ],
            ),
        ],
      ),
    );
  }

  /// Clearance above the compact nav pill.
  ///
  /// Belt and suspenders on phones because `Scaffold`'s reported bottom padding
  /// and the manually computed nav footprint disagree depending on how the body
  /// was built; the larger of the two is always right. Above compact there is
  /// no bottom nav at all — the shell uses a rail — so the whole calculation
  /// collapses to a plain margin.
  double _bottomClearance(BuildContext context) {
    if (context.windowSize.hasSideNav) return 16;
    final keyboardOpen = _keyboardHeight > 0;
    if (keyboardOpen) return 8;
    final paddingBottom = MediaQuery.paddingOf(context).bottom;
    final viewPaddingBottom = MediaQuery.viewPaddingOf(context).bottom;
    return math.max(paddingBottom, viewPaddingBottom + 72) + 8;
  }
}

/// The message list, composer and chips, capped to a reading width.
class _ChatColumn extends StatelessWidget {
  const _ChatColumn({
    required this.layout,
    required this.colors,
    required this.messages,
    required this.keyFor,
    required this.scrollController,
    required this.streamingText,
    required this.toolLabel,
    required this.isStreaming,
    required this.inputController,
    required this.hasText,
    required this.onSend,
    required this.onChipTap,
    required this.bottomClearance,
    required this.onOpenConversations,
  });

  final ChatLayout layout;
  final AppColorScheme colors;
  final List<ChatMessage> messages;
  final GlobalKey Function(String) keyFor;
  final ScrollController scrollController;
  final ValueNotifier<String> streamingText;
  final ValueNotifier<String?> toolLabel;
  final bool isStreaming;
  final TextEditingController inputController;
  final bool hasText;
  final VoidCallback onSend;
  final ValueChanged<String> onChipTap;
  final double bottomClearance;

  /// Null when the sidebar is visible — the affordance would be redundant.
  final VoidCallback? onOpenConversations;

  @override
  Widget build(BuildContext context) {
    final showChips = messages.length < 4 && !isStreaming;
    final lastIndex = messages.length - 1;

    return LayoutBuilder(
      builder: (context, constraints) {
        final width = layout.columnWidth(constraints.maxWidth);
        return Align(
          alignment: Alignment.topCenter,
          child: SizedBox(
            key: kJeffChatColumnKey,
            width: width,
            child: Column(
              children: [
                Row(
                  children: [
                    const Expanded(child: JeffHeader()),
                    if (onOpenConversations != null)
                      IconButton(
                        onPressed: onOpenConversations,
                        icon: const Icon(LucideIcons.messageSquare, size: 20),
                        color: colors.textSecondary,
                        tooltip: 'Saved chats',
                      ),
                  ],
                ),
                Expanded(
                  child: ListView.builder(
                    controller: scrollController,
                    padding: const EdgeInsets.only(bottom: 24),
                    itemCount: messages.length,
                    itemBuilder: (context, index) {
                      final msg = messages[index];
                      if (msg.role == 'model') {
                        // Only the LAST model message can be the streaming one.
                        final isLive = isStreaming && index == lastIndex;
                        return RepaintBoundary(
                          child: ModelMessage(
                            text: msg.text,
                            isWelcome: msg.id == 'welcome',
                            messageId: msg.id,
                            streamingText: isLive ? streamingText : null,
                            toolLabel: isLive ? toolLabel : null,
                          ),
                        );
                      }
                      return KeyedSubtree(
                        key: keyFor(msg.id),
                        child: Align(
                          alignment: Alignment.centerRight,
                          child: ConstrainedBox(
                            constraints: BoxConstraints(
                              maxWidth: width * layout.bubbleMaxFraction,
                            ),
                            child: UserMessage(text: msg.text),
                          ),
                        ),
                      );
                    },
                  ),
                ),
                if (showChips) SuggestedChips(onChipTap: onChipTap),
                const SizedBox(height: 8),
                ChatInput(
                  controller: inputController,
                  hasText: hasText,
                  onSend: onSend,
                ),
                SizedBox(height: bottomClearance),
              ],
            ),
          ),
        );
      },
    );
  }
}

// ---------------------------------------------------------------------------
// Slow ambient green wash — three soft orbs in the primary-green family
// drifting independently. No competing hues, no harsh edges; the period is
// long enough that movement reads as atmosphere rather than motion.
// ---------------------------------------------------------------------------
class _AnimatedMeshBackground extends StatelessWidget {
  const _AnimatedMeshBackground({
    required this.animation,
    required this.isDark,
    required this.colors,
  });

  final Animation<double> animation;
  final bool isDark;
  final AppColorScheme colors;

  static const _greenLight = AppColors.cardGreenLightBg;
  static const _greenDeep = AppColors.cardGreenDarkBg;
  static const _greenCool = Color(0xFFA7D4C5);

  @override
  Widget build(BuildContext context) {
    final size = MediaQuery.sizeOf(context);
    return AnimatedBuilder(
      animation: animation,
      builder: (context, _) {
        final t = animation.value * 2 * math.pi;
        return Stack(
          children: [
            Positioned.fill(
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.topRight,
                    end: Alignment.bottomLeft,
                    colors: [
                      _greenLight.withValues(alpha: isDark ? 0.25 : 0.30),
                      _greenLight.withValues(alpha: 0),
                    ],
                  ),
                ),
              ),
            ),
            Positioned(
              top: -160 + math.sin(t) * 28,
              right: -120 + math.cos(t * 0.7) * 22,
              child: _GradientOrb(
                diameter: 540,
                color: _greenLight.withValues(alpha: isDark ? 0.10 : 0.48),
              ),
            ),
            Positioned(
              bottom: -120 + math.cos(t * 0.6 + 1) * 24,
              left: -100 + math.sin(t * 0.5 + 2) * 18,
              child: _GradientOrb(
                diameter: 460,
                color: _greenDeep.withValues(alpha: isDark ? 0.05 : 0.35),
              ),
            ),
            Positioned(
              top: size.height * 0.42 + math.sin(t * 0.4 + 3) * 18,
              left: size.width * 0.25 + math.cos(t * 0.3 + 1) * 14,
              child: _GradientOrb(
                diameter: 320,
                color: _greenCool.withValues(alpha: isDark ? 0.04 : 0.45),
              ),
            ),
          ],
        );
      },
    );
  }
}

class _GradientOrb extends StatelessWidget {
  const _GradientOrb({required this.diameter, required this.color});
  final double diameter;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: diameter,
      height: diameter,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: RadialGradient(
          colors: [color, color.withValues(alpha: 0)],
          stops: const [0.0, 1.0],
        ),
      ),
    );
  }
}
