class ChatMessage {
  ChatMessage({
    required this.id,
    required this.role,
    required this.text,
  });

  final String id;
  final String role; // 'user' | 'model'
  String text;
}
