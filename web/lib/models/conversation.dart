import '../services/api/json.dart';

/// A saved Jeff conversation (ADR 021).
///
/// Chat used to live only in memory, which meant a conversation started on the
/// phone did not exist on the iPad and a reinstall lost it. These are
/// server-held, so a thread follows the user across every surface — which is
/// the same reason this screen is being made to work on web and tablet at all.
class Conversation {
  const Conversation({
    required this.id,
    required this.title,
    required this.updatedAt,
    required this.messageCount,
  });

  final String id;
  final String title;
  final DateTime updatedAt;
  final int messageCount;

  factory Conversation.fromJson(Map<String, dynamic> json) => Conversation(
        id: asString(json['id']),
        title: asString(json['title']),
        updatedAt: DateTime.parse(asString(json['updated_at'])),
        messageCount: (json['message_count'] as num?)?.toInt() ?? 0,
      );
}

/// A conversation with its full transcript.
class ConversationDetail {
  const ConversationDetail({
    required this.id,
    required this.title,
    required this.messages,
  });

  final String id;
  final String title;
  final List<ConversationTurn> messages;

  factory ConversationDetail.fromJson(Map<String, dynamic> json) =>
      ConversationDetail(
        id: asString(json['id']),
        title: asString(json['title']),
        messages: [
          for (final m in (json['messages'] as List? ?? const []))
            ConversationTurn.fromJson(m as Map<String, dynamic>),
        ],
      );
}

/// One stored turn. `role` is the v1 wire vocabulary (`user` | `model`), the
/// same words `ChatMessage` uses, so a loaded transcript drops straight into
/// the message list with no translation.
class ConversationTurn {
  const ConversationTurn({required this.id, required this.role, required this.text});

  final String id;
  final String role;
  final String text;

  factory ConversationTurn.fromJson(Map<String, dynamic> json) => ConversationTurn(
        id: asString(json['id']),
        role: asString(json['role']),
        text: asString(json['text']),
      );
}
