import 'dart:convert';

import '../models/chat_message.dart';
import '../models/conversation.dart';
import '../services/api/api_client.dart';
import '../services/api/json.dart';

/// One thing that happened during a streaming turn (ADR 021).
///
/// A closed set rather than raw server frames: the wire format should be able
/// to change without the widget tree knowing.
sealed class JeffEvent {
  const JeffEvent();
}

/// A fragment of the reply. Many per turn; append in order.
class JeffDelta extends JeffEvent {
  const JeffDelta(this.text);
  final String text;
}

/// Jeff called a tool. Surfaced so the UI can say what it is doing instead of
/// showing nothing for the several seconds a drill-down costs.
class JeffToolCall extends JeffEvent {
  const JeffToolCall(this.name);
  final String name;
}

/// The turn finished. Carries the conversation it was saved into, if any.
class JeffDone extends JeffEvent {
  const JeffDone({this.conversationId, this.title, this.notSaved});
  final String? conversationId;
  final String? title;

  /// Set when the answer arrived but could not be saved — the user is at the
  /// five-conversation cap. The reply is still good; only the saving failed.
  final String? notSaved;
}

/// The turn died. Carries copy to show, never a stack trace.
class JeffError extends JeffEvent {
  const JeffError(this.text);
  final String text;
}

/// "Jeff" AI chat — proxied through the backend. The model, the system prompt
/// and the tool belt live server-side; the client sends a message and renders
/// what comes back.
abstract interface class AiRepository {
  /// Stream a turn. [conversationId] continues a saved conversation — when it
  /// is set the server reads the transcript itself and [history] is ignored,
  /// which is what stops a client asserting what Jeff said earlier.
  Stream<JeffEvent> stream({
    required String message,
    List<ChatMessage> history,
    String? conversationId,
    bool save,
  });

  Future<List<Conversation>> listConversations();
  Future<Conversation> createConversation({String? title});
  Future<ConversationDetail> getConversation(String id);
  Future<Conversation> renameConversation(String id, String title);
  Future<void> deleteConversation(String id);
}

class ApiAiRepository implements AiRepository {
  ApiAiRepository(this._api);

  final ApiClient _api;

  @override
  Stream<JeffEvent> stream({
    required String message,
    List<ChatMessage> history = const [],
    String? conversationId,
    bool save = false,
  }) async* {
    // Only real turns: the canned welcome and the empty placeholder that holds
    // the streaming reply's slot are UI, not conversation. Capped at the most
    // recent 20 — the server ignores this entirely for a saved conversation.
    final turns = history
        .where((m) => m.id != 'welcome' && m.text.trim().isNotEmpty)
        .map((m) => {'role': m.role, 'text': m.text})
        .toList();
    final recent = turns.length > 20 ? turns.sublist(turns.length - 20) : turns;

    final frames = _api.postSse(
      '/api/v1/ai/stream',
      body: {
        'message': message,
        'history': conversationId == null ? recent : const [],
        if (conversationId != null) 'conversation_id': conversationId,
        'save': save,
      },
    );

    await for (final frame in frames) {
      final payload = jsonDecode(frame.data) as Map<String, dynamic>;
      switch (frame.event) {
        case 'delta':
          yield JeffDelta(asString(payload['text']));
        case 'tool':
          yield JeffToolCall(asString(payload['name']));
        case 'done':
          yield JeffDone(
            conversationId: payload['conversation_id'] as String?,
            title: payload['title'] as String?,
            notSaved: payload['not_saved'] as String?,
          );
        case 'error':
          yield JeffError(asString(payload['text']));
      }
    }
  }

  @override
  Future<List<Conversation>> listConversations() async {
    final json = await _api.getJson('/api/v1/ai/conversations');
    return [
      for (final c in (json['conversations'] as List? ?? const []))
        Conversation.fromJson(c as Map<String, dynamic>),
    ];
  }

  @override
  Future<Conversation> createConversation({String? title}) async {
    final json = await _api.postJson(
      '/api/v1/ai/conversations',
      body: {if (title != null) 'title': title},
    );
    return Conversation.fromJson(json);
  }

  @override
  Future<ConversationDetail> getConversation(String id) async {
    return ConversationDetail.fromJson(
      await _api.getJson('/api/v1/ai/conversations/$id'),
    );
  }

  @override
  Future<Conversation> renameConversation(String id, String title) async {
    // PATCH, not PUT: a rename replaces one field, and the route is defined
    // that way server-side.
    final json = await _api.request(
      'PATCH',
      '/api/v1/ai/conversations/$id',
      body: {'title': title},
    );
    return Conversation.fromJson(Map<String, dynamic>.from(json as Map));
  }

  @override
  Future<void> deleteConversation(String id) async {
    await _api.request('DELETE', '/api/v1/ai/conversations/$id');
  }
}
