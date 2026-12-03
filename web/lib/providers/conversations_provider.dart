import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../models/conversation.dart';
import '../repositories/ai_repository.dart';
import 'ai_provider.dart';

/// The server-side cap (ADR 021). Mirrored from `MAX_CONVERSATIONS` in the
/// contract; the list response echoes it, so changing the number does not need
/// a client release.
const int kDefaultMaxConversations = 5;

/// The saved-conversation list.
///
/// A notifier rather than a `FutureProvider` because the list changes from
/// several directions — a streamed turn creates one, the sidebar deletes one, a
/// rename retitles one — and each wants to update it without a refetch and the
/// flicker that comes with it.
class ConversationsNotifier extends StateNotifier<AsyncValue<List<Conversation>>> {
  ConversationsNotifier(this._repo) : super(const AsyncValue.loading()) {
    load();
  }

  final AiRepository _repo;

  /// Conversations created locally that the server has not returned yet.
  ///
  /// This exists because of a real race, not a theoretical one. The screen
  /// starts `load()` on open; a fast user sends a message before it resolves;
  /// the `done` frame upserts the new conversation; then the in-flight fetch —
  /// which was issued before the conversation existed — lands and replaces the
  /// list, and the chat the user just started disappears from the sidebar until
  /// something else refreshes it.
  ///
  /// Entries drop out as soon as a fetch confirms them, so this never grows and
  /// never resurrects something that was deleted.
  final Map<String, Conversation> _pending = {};

  /// Guards against an older fetch overwriting a newer one — two loads can be
  /// in flight after a delete-then-reload.
  int _generation = 0;

  Future<void> load() async {
    final generation = ++_generation;
    final fetched = await AsyncValue.guard(_repo.listConversations);
    if (generation != _generation || !mounted) return;
    state = fetched.whenData(_merge);
  }

  List<Conversation> _merge(List<Conversation> fetched) {
    final seen = {for (final c in fetched) c.id};
    _pending.removeWhere((id, _) => seen.contains(id));
    if (_pending.isEmpty) return fetched;
    // Locally created ones first: they are, by definition, the most recent.
    return [..._pending.values, ...fetched];
  }

  /// Fold a newly saved conversation in without refetching.
  ///
  /// Called from the streaming turn's `done` frame, at which point the answer
  /// is already on screen — a refetch here would blank the sidebar for a beat
  /// and tell the user nothing new.
  void upsert(Conversation conversation) {
    _pending[conversation.id] = conversation;
    final current = state.value ?? const <Conversation>[];
    state = AsyncValue.data([
      conversation,
      ...current.where((c) => c.id != conversation.id),
    ]);
  }

  Future<void> remove(String id) async {
    final current = state.value ?? const <Conversation>[];
    // Optimistic: the row goes on tap. On failure the list reloads, so a
    // conversation can never look deleted while still existing.
    _pending.remove(id);
    state = AsyncValue.data(current.where((c) => c.id != id).toList());
    try {
      await _repo.deleteConversation(id);
    } catch (_) {
      await load();
    }
  }
}

final conversationsProvider =
    StateNotifierProvider<ConversationsNotifier, AsyncValue<List<Conversation>>>(
  (ref) => ConversationsNotifier(ref.watch(aiRepositoryProvider)),
);
