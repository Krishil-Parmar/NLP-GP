import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../models/chat_message.dart';
import '../models/conversation.dart';
import '../providers/ai_provider.dart';
import '../providers/conversations_provider.dart';
import '../providers/jeff_insights_provider.dart';
import '../repositories/ai_repository.dart';
import '../repositories/jeff_summary_repository.dart';
import '../widgets/figure_chat/figure_reply.dart';
import '../widgets/figure_chat/figure_style.dart';

/// Jeff's chat, where the figure is the message.
///
/// One full-width column on a flat grey ground. Each turn is the question in
/// a black bubble on the right, then Jeff's reply: his verdict drawn on a
/// figure that answers that particular question, then the rest at reading
/// width. Older turns stay in the thread at full size and colour, so the
/// conversation is still there to scroll back through.
///
/// The streaming, saving and saved-chat logic is the same as `AIScreen`'s.
class JeffScreen extends ConsumerStatefulWidget {
  const JeffScreen({super.key});

  @override
  ConsumerState<JeffScreen> createState() => _JeffScreenState();
}

/// The questions the four figures answer, offered on an empty chat.
const _starters = [
  'Why am I over budget on entertainment?',
  'When do I actually get to Japan?',
  "What's coming out before payday?",
  'Did Spotify go up?',
];

const double _maxWidth = 1120;

class _JeffScreenState extends ConsumerState<JeffScreen> {
  final List<ChatMessage> _messages = [];
  final _input = TextEditingController();
  final _inputFocus = FocusNode();
  final _scroll = ScrollController();
  final Map<String, GlobalKey> _turnKeys = {};

  /// The streamed reply, outside setState so a token repaints one subtree.
  final ValueNotifier<String> _streamingText = ValueNotifier('');
  final ValueNotifier<String?> _toolLabel = ValueNotifier(null);

  StreamSubscription<JeffEvent>? _turn;
  bool _isStreaming = false;
  bool _hasText = false;
  int _idCounter = 0;
  String? _conversationId;

  /// The model message being streamed right now, if any.
  String? _liveId;

  @override
  void initState() {
    super.initState();
    _input.addListener(() {
      final hasText = _input.text.trim().isNotEmpty;
      if (hasText != _hasText) setState(() => _hasText = hasText);
    });
    WidgetsBinding.instance.addPostFrameCallback((_) => _consumePendingPrompt());
  }

  @override
  void dispose() {
    _turn?.cancel();
    _input.dispose();
    _inputFocus.dispose();
    _scroll.dispose();
    _streamingText.dispose();
    _toolLabel.dispose();
    super.dispose();
  }

  void _consumePendingPrompt() {
    if (!mounted) return;
    final prompt = ref.read(pendingJeffPromptProvider);
    if (prompt == null || prompt.trim().isEmpty) return;
    ref.read(pendingJeffPromptProvider.notifier).state = null;
    _send(prompt);
  }

  GlobalKey _keyFor(String id) => _turnKeys.putIfAbsent(id, GlobalKey.new);

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scroll.hasClients) return;
      _scroll.animateTo(
        _scroll.position.maxScrollExtent,
        duration: const Duration(milliseconds: 300),
        curve: Curves.easeOut,
      );
    });
  }

  /// Put the question of the turn that just finished at the top of the view,
  /// so the start of the answer is what you read.
  void _revealQuestion(String userId) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final ctx = _turnKeys[userId]?.currentContext;
      if (ctx == null) return;
      Scrollable.ensureVisible(
        ctx,
        alignment: 0.0,
        duration: const Duration(milliseconds: 350),
        curve: Curves.easeOutCubic,
      );
    });
  }

  void _send(String text) {
    final trimmed = text.trim();
    if (trimmed.isEmpty || _isStreaming) return;

    final history = List<ChatMessage>.of(_messages);
    final userMsg = ChatMessage(id: 'user_${_idCounter++}', role: 'user', text: trimmed);
    final modelMsg = ChatMessage(id: 'model_${_idCounter++}', role: 'model', text: '');

    _streamingText.value = '';
    _toolLabel.value = null;
    setState(() {
      _messages
        ..add(userMsg)
        ..add(modelMsg);
      _isStreaming = true;
      _liveId = modelMsg.id;
      _input.clear();
    });
    _scrollToBottom();

    // Saved from the first turn, so a chat worth keeping already is.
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
                _streamingText.value += text;
                _toolLabel.value = null;
              case JeffToolCall(:final name):
                _toolLabel.value = _toolLabelFor(name);
              case JeffDone(:final conversationId, :final title, :final notSaved):
                if (conversationId != null) {
                  _conversationId = conversationId;
                  ref.read(conversationsProvider.notifier).upsert(
                        Conversation(
                          id: conversationId,
                          title: title ?? trimmed,
                          updatedAt: DateTime.now(),
                          messageCount: _messages.length,
                        ),
                      );
                }
                if (notSaved != null) _notify("You've got $kDefaultMaxConversations saved chats, so this one isn't saved. Delete one to keep it.");
              case JeffError(:final text):
                _streamingText.value = text;
            }
          },
          onError: (_) {
            _streamingText.value = 'Oof, my brain glitched \u{1F9E0}\n\nTry again in a sec.';
            _finishTurn(modelMsg, userMsg.id);
          },
          onDone: () => _finishTurn(modelMsg, userMsg.id),
        );
  }

  void _finishTurn(ChatMessage modelMsg, String userId) {
    if (!mounted || _liveId != modelMsg.id) return;
    setState(() {
      modelMsg.text = _streamingText.value;
      _isStreaming = false;
      _liveId = null;
    });
    _toolLabel.value = null;
    _revealQuestion(userId);
    _inputFocus.requestFocus();
  }

  static String _toolLabelFor(String name) => switch (name) {
        'get_month' || 'get_cashflow' => 'Pulling your numbers',
        'get_transactions' => 'Checking your transactions',
        'get_trend' || 'compare_periods' => 'Comparing periods',
        'get_recurring' => 'Checking your bills and subscriptions',
        'project_cashflow' || 'simulate_plan' || 'simulate_spend' => 'Running the maths',
        'get_goals' => 'Checking your goals',
        'refresh_data' => 'Refreshing your bank data',
        'save_fact' => 'Making a note',
        _ => 'Working on it',
      };

  void _notify(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        backgroundColor: FigureColors.ink,
        content: Text(text, style: FigureType.text(15, color: FigureColors.white)),
      ),
    );
  }

  void _stopTurn() {
    _turn?.cancel();
    _turn = null;
    _isStreaming = false;
    _liveId = null;
    _streamingText.value = '';
    _toolLabel.value = null;
  }

  void _newChat() {
    setState(() {
      _stopTurn();
      _conversationId = null;
      _messages.clear();
      _turnKeys.clear();
    });
    _inputFocus.requestFocus();
  }

  Future<void> _openConversation(Conversation conversation) async {
    setState(_stopTurn);
    try {
      final detail = await ref.read(aiRepositoryProvider).getConversation(conversation.id);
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
      _notify("Couldn't open that chat.");
    }
  }

  Future<void> _deleteConversation(Conversation conversation) async {
    await ref.read(conversationsProvider.notifier).remove(conversation.id);
    if (conversation.id == _conversationId) _newChat();
  }

  void _openChats() {
    showDialog<void>(
      context: context,
      barrierColor: const Color(0x66121212),
      builder: (dialogContext) => _ChatsDialog(
        activeId: _conversationId,
        onOpen: (c) {
          Navigator.of(dialogContext).pop();
          _openConversation(c);
        },
        onNew: () {
          Navigator.of(dialogContext).pop();
          _newChat();
        },
        onDelete: _deleteConversation,
      ),
    );
  }

  /// Turns as (question, reply) pairs, in order. A reply with no question
  /// before it (only possible in a malformed transcript) stands alone.
  List<(ChatMessage?, ChatMessage?)> get _turns {
    final out = <(ChatMessage?, ChatMessage?)>[];
    ChatMessage? pending;
    for (final m in _messages) {
      if (m.role == 'user') {
        if (pending != null) out.add((pending, null));
        pending = m;
      } else {
        out.add((pending, m));
        pending = null;
      }
    }
    if (pending != null) out.add((pending, null));
    return out;
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(pendingJeffPromptProvider, (_, prompt) {
      if (prompt != null) _consumePendingPrompt();
    });
    final summary = ref.watch(jeffSummaryProvider).valueOrNull;
    final turns = _turns;

    return Scaffold(
      backgroundColor: FigureColors.ground,
      body: SafeArea(
        child: Column(
          children: [
            _Header(summary: summary, onChats: _openChats, onNew: _newChat, canStartNew: _messages.isNotEmpty),
            Expanded(
              child: turns.isEmpty
                  ? _Welcome(onAsk: _send)
                  : ListView.builder(
                      controller: _scroll,
                      padding: const EdgeInsets.fromLTRB(0, 8, 0, 32),
                      itemCount: turns.length,
                      itemBuilder: (context, i) {
                        final (question, reply) = turns[i];
                        return _Column(
                          child: Padding(
                            padding: EdgeInsets.only(top: i == 0 ? 0 : 44),
                            child: _Turn(
                              key: question == null ? null : _keyFor(question.id),
                              question: question,
                              reply: reply,
                              liveId: _liveId,
                              streamingText: _streamingText,
                              toolLabel: _toolLabel,
                            ),
                          ),
                        );
                      },
                    ),
            ),
            _Column(
              child: Padding(
                padding: const EdgeInsets.only(top: 8, bottom: 24),
                child: _Composer(
                  controller: _input,
                  focusNode: _inputFocus,
                  enabled: !_isStreaming && _hasText,
                  onSend: () => _send(_input.text),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Centres [child] in the reading column with the screen's side margins.
class _Column extends StatelessWidget {
  const _Column({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final narrow = MediaQuery.sizeOf(context).width < 640;
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: _maxWidth),
        child: Padding(
          padding: EdgeInsets.symmetric(horizontal: narrow ? 20 : 40),
          child: child,
        ),
      ),
    );
  }
}

class _Header extends StatelessWidget {
  const _Header({
    required this.summary,
    required this.onChats,
    required this.onNew,
    required this.canStartNew,
  });

  final JeffSummary? summary;
  final VoidCallback onChats;
  final VoidCallback onNew;
  final bool canStartNew;

  @override
  Widget build(BuildContext context) {
    final narrow = MediaQuery.sizeOf(context).width < 640;
    final s = summary;
    final pay = s?.nextPayDate;
    return Padding(
      padding: EdgeInsets.fromLTRB(narrow ? 20 : 40, 20, narrow ? 20 : 40, 20),
      // A Row, not a Wrap: a Wrap sizes to its content, so spaceBetween had
      // no room to spread into and the whole header sat in the middle.
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          Semantics(
            header: true,
            child: Text(
              'jeff',
              style: FigureType.display(26).copyWith(
                fontWeight: FontWeight.w900,
                fontVariations: const [FontVariation('wght', 900), FontVariation('wdth', 125)],
                letterSpacing: -0.8,
              ),
            ),
          ),
          const SizedBox(width: 24),
          Expanded(
            child: Wrap(
              alignment: WrapAlignment.end,
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 24,
              runSpacing: 8,
              children: [
                if (s?.safeToSpend != null)
                  _Figure(label: 'Safe to spend', value: money(s!.safeToSpend!)),
                if (pay != null) _Figure(label: 'Payday', value: '${weekdayDay(pay)} ${monthShort(pay)}'),
                _HeaderButton(label: 'Saved chats', onPressed: onChats),
                if (canStartNew) _HeaderButton(label: 'New chat', onPressed: onNew),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _Figure extends StatelessWidget {
  const _Figure({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Text.rich(
      TextSpan(
        style: FigureType.text(15),
        children: [
          TextSpan(text: '$label '),
          TextSpan(text: value, style: FigureType.text(15, weight: FontWeight.w700)),
        ],
      ),
    );
  }
}

class _HeaderButton extends StatelessWidget {
  const _HeaderButton({required this.label, required this.onPressed});
  final String label;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return OutlinedButton(
      onPressed: onPressed,
      style: OutlinedButton.styleFrom(
        foregroundColor: FigureColors.ink,
        side: const BorderSide(color: FigureColors.ink, width: 1.5),
        shape: const StadiumBorder(),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        textStyle: FigureType.text(14, weight: FontWeight.w700),
      ),
      child: Text(label),
    );
  }
}

/// The empty chat: what Jeff can draw, as questions to tap.
class _Welcome extends ConsumerWidget {
  const _Welcome({required this.onAsk});
  final ValueChanged<String> onAsk;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final insights = ref.watch(jeffInsightsProvider).valueOrNull ?? const [];
    final width = MediaQuery.sizeOf(context).width;
    return SingleChildScrollView(
      child: _Column(
        child: Padding(
          padding: EdgeInsets.only(top: width < 640 ? 24 : 72, bottom: 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Ask about your money.', style: FigureType.display(width < 640 ? 38 : 64)),
              const SizedBox(height: 14),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 620),
                child: Text(
                  "I'll answer straight, and draw it when a picture says it faster.",
                  style: FigureType.text(18, color: FigureColors.body, height: 1.5),
                ),
              ),
              if (insights.isNotEmpty) ...[
                const SizedBox(height: 40),
                Text('Jeff noticed', style: FigureType.text(14, weight: FontWeight.w700, color: FigureColors.muted)),
                const SizedBox(height: 12),
                for (final insight in insights.take(3))
                  Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: _Noticed(
                      text: insight.body,
                      onTap: () {
                        ref.read(jeffInsightsProvider.notifier).markActed(insight.id);
                        onAsk(insight.chatPrompt);
                      },
                    ),
                  ),
              ],
              const SizedBox(height: 32),
              Wrap(
                spacing: 10,
                runSpacing: 10,
                children: [
                  for (final q in _starters) _Chip(label: q, onTap: () => onAsk(q)),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Noticed extends StatelessWidget {
  const _Noticed({required this.text, required this.onTap});
  final String text;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: FigureColors.yellow,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Flexible(child: Text(text, style: FigureType.text(15.5, weight: FontWeight.w600))),
                const SizedBox(width: 16),
                Text('Ask', style: FigureType.text(15, weight: FontWeight.w800)),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _Chip extends StatelessWidget {
  const _Chip({required this.label, required this.onTap});
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return OutlinedButton(
      onPressed: onTap,
      style: OutlinedButton.styleFrom(
        foregroundColor: FigureColors.ink,
        side: const BorderSide(color: FigureColors.ink, width: 1.5),
        shape: const StadiumBorder(),
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 16),
        textStyle: FigureType.text(15, weight: FontWeight.w600),
      ),
      child: Text(label),
    );
  }
}

class _Turn extends StatelessWidget {
  const _Turn({
    super.key,
    required this.question,
    required this.reply,
    required this.liveId,
    required this.streamingText,
    required this.toolLabel,
  });

  final ChatMessage? question;
  final ChatMessage? reply;
  final String? liveId;
  final ValueNotifier<String> streamingText;
  final ValueNotifier<String?> toolLabel;

  @override
  Widget build(BuildContext context) {
    final r = reply;
    final live = r != null && r.id == liveId;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (question != null) ...[
          Align(alignment: Alignment.centerRight, child: _Bubble(text: question!.text)),
          const SizedBox(height: 18),
        ],
        if (r != null)
          live
              ? ValueListenableBuilder<String>(
                  valueListenable: streamingText,
                  builder: (context, text, _) => text.isEmpty
                      ? _Working(label: toolLabel)
                      : FigureReplyView(text: text, large: true, animate: true),
                )
              : FigureReplyView(text: r.text, large: true, animate: false),
      ],
    );
  }
}

class _Bubble extends StatelessWidget {
  const _Bubble({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) {
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 640),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 14),
        decoration: const BoxDecoration(
          color: FigureColors.ink,
          borderRadius: BorderRadius.only(
            topLeft: Radius.circular(22),
            topRight: Radius.circular(22),
            bottomLeft: Radius.circular(22),
            bottomRight: Radius.circular(4),
          ),
        ),
        child: Text(text, style: FigureType.text(19, weight: FontWeight.w700, color: FigureColors.white)),
      ),
    );
  }
}

/// Before the first word: what Jeff is doing, beside a red block that pulses.
class _Working extends StatefulWidget {
  const _Working({required this.label});
  final ValueNotifier<String?> label;

  @override
  State<_Working> createState() => _WorkingState();
}

class _WorkingState extends State<_Working> with SingleTickerProviderStateMixin {
  late final AnimationController _pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 700),
  )..repeat(reverse: true);

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final still = MediaQuery.of(context).disableAnimations;
    return Row(
      children: [
        AnimatedBuilder(
          animation: _pulse,
          builder: (context, _) => Container(
            width: 14 + (still ? 0 : 22 * _pulse.value),
            height: 14,
            color: FigureColors.red,
          ),
        ),
        const SizedBox(width: 14),
        ValueListenableBuilder<String?>(
          valueListenable: widget.label,
          builder: (context, label, _) => Text(
            '${label ?? 'Thinking'}…',
            style: FigureType.text(15, weight: FontWeight.w600, color: FigureColors.muted),
          ),
        ),
      ],
    );
  }
}

class _Composer extends StatelessWidget {
  const _Composer({
    required this.controller,
    required this.focusNode,
    required this.enabled,
    required this.onSend,
  });

  final TextEditingController controller;
  final FocusNode focusNode;
  final bool enabled;
  final VoidCallback onSend;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.fromLTRB(22, 6, 6, 6),
      decoration: BoxDecoration(
        color: FigureColors.white,
        border: Border.all(color: FigureColors.ink, width: 1.5),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        children: [
          Expanded(
            child: TextField(
              controller: controller,
              focusNode: focusNode,
              autofocus: true,
              textInputAction: TextInputAction.send,
              onSubmitted: (_) {
                if (enabled) onSend();
                focusNode.requestFocus();
              },
              style: FigureType.text(17),
              cursorColor: FigureColors.ink,
              decoration: InputDecoration(
                isCollapsed: true,
                border: InputBorder.none,
                hintText: 'Ask Jeff about your money',
                hintStyle: FigureType.text(17, color: FigureColors.muted),
                contentPadding: const EdgeInsets.symmetric(vertical: 12),
              ),
            ),
          ),
          const SizedBox(width: 8),
          FilledButton(
            onPressed: enabled ? onSend : null,
            style: FilledButton.styleFrom(
              backgroundColor: FigureColors.ink,
              foregroundColor: FigureColors.white,
              disabledBackgroundColor: FigureColors.track,
              disabledForegroundColor: FigureColors.muted,
              minimumSize: const Size(0, 46),
              padding: const EdgeInsets.symmetric(horizontal: 24),
              shape: const StadiumBorder(),
              textStyle: FigureType.display(16),
            ),
            child: const Text('Ask'),
          ),
        ],
      ),
    );
  }
}

/// Saved chats: open one, delete one, or start fresh. Five is the cap, and the
/// count is shown so the limit is never a surprise.
class _ChatsDialog extends ConsumerWidget {
  const _ChatsDialog({
    required this.activeId,
    required this.onOpen,
    required this.onNew,
    required this.onDelete,
  });

  final String? activeId;
  final ValueChanged<Conversation> onOpen;
  final VoidCallback onNew;
  final ValueChanged<Conversation> onDelete;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final async = ref.watch(conversationsProvider);
    final chats = async.valueOrNull ?? const <Conversation>[];
    return Dialog(
      backgroundColor: FigureColors.ground,
      surfaceTintColor: Colors.transparent,
      shape: const RoundedRectangleBorder(
        side: BorderSide(color: FigureColors.ink, width: 1.5),
      ),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 520),
        child: Padding(
          padding: const EdgeInsets.all(28),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Expanded(child: Text('Saved chats', style: FigureType.display(28))),
                  Text(
                    '${chats.length} of $kDefaultMaxConversations',
                    style: FigureType.text(14, weight: FontWeight.w700, color: FigureColors.muted),
                  ),
                ],
              ),
              const SizedBox(height: 18),
              if (async.isLoading && chats.isEmpty)
                const Padding(
                  padding: EdgeInsets.all(20),
                  child: Center(child: CircularProgressIndicator(color: FigureColors.ink)),
                )
              else if (chats.isEmpty)
                Text(
                  'Nothing saved yet. A chat is kept from its first question.',
                  style: FigureType.text(15, color: FigureColors.body),
                )
              else
                for (final c in chats)
                  Container(
                    decoration: const BoxDecoration(
                      border: Border(top: BorderSide(color: FigureColors.rule, width: 1.5)),
                    ),
                    child: Row(
                      children: [
                        if (c.id == activeId)
                          Container(width: 6, height: 26, color: FigureColors.red, margin: const EdgeInsets.only(right: 12)),
                        Expanded(
                          child: InkWell(
                            onTap: () => onOpen(c),
                            child: Padding(
                              padding: const EdgeInsets.symmetric(vertical: 14),
                              child: Text(
                                c.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: FigureType.text(16, weight: FontWeight.w600),
                              ),
                            ),
                          ),
                        ),
                        TextButton(
                          onPressed: () => onDelete(c),
                          style: TextButton.styleFrom(
                            foregroundColor: FigureColors.overText,
                            textStyle: FigureType.text(14, weight: FontWeight.w700),
                          ),
                          child: const Text('Delete'),
                        ),
                      ],
                    ),
                  ),
              const SizedBox(height: 20),
              Align(
                alignment: Alignment.centerLeft,
                child: FilledButton(
                  onPressed: onNew,
                  style: FilledButton.styleFrom(
                    backgroundColor: FigureColors.ink,
                    foregroundColor: FigureColors.white,
                    shape: const StadiumBorder(),
                    padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 16),
                    textStyle: FigureType.text(15, weight: FontWeight.w800),
                  ),
                  child: const Text('New chat'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
