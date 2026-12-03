import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../models/jeff_insight.dart';
import '../repositories/jeff_insights_repository.dart';
import '../services/api/api_client.dart';

final jeffInsightsRepositoryProvider = Provider<JeffInsightsRepository>(
  (ref) => ApiJeffInsightsRepository(ref.watch(apiClientProvider)),
);

/// Pending insight cards, highest score first. Cards stay in the feed across
/// sessions until the user acts (tap → chat) or dismisses — deliberately no
/// shown-once auto-expiry, so a glance doesn't burn the card. Actions are
/// optimistic: the card leaves the strip immediately; the status write is
/// fire-and-forget (a lost write just means the card reappears next fetch,
/// which is the safe failure).
class JeffInsightsNotifier extends AsyncNotifier<List<JeffInsight>> {
  @override
  Future<List<JeffInsight>> build() async {
    try {
      return await ref.watch(jeffInsightsRepositoryProvider).pending();
    } catch (_) {
      // The card strip is an extra — a failed fetch must never break the
      // chat screen. Empty feed == no strip.
      return const [];
    }
  }

  void dismiss(String insightId) => _close(insightId, 'dismissed');

  /// The user tapped the card into a chat — the strongest engagement signal.
  void markActed(String insightId) => _close(insightId, 'acted');

  void _close(String insightId, String status) {
    final current = state.valueOrNull ?? const <JeffInsight>[];
    state = AsyncData([
      for (final insight in current)
        if (insight.id != insightId) insight,
    ]);
    unawaited(
      ref
          .read(jeffInsightsRepositoryProvider)
          .setStatus(insightId, status)
          .catchError((_) {}),
    );
  }
}

final jeffInsightsProvider =
    AsyncNotifierProvider<JeffInsightsNotifier, List<JeffInsight>>(
  JeffInsightsNotifier.new,
);

/// One-shot handoff from an insight card (on Home) to the Jeff tab: Home
/// sets the prompt and navigates; AIScreen consumes it (sends it as the
/// user's message) and clears it. Survives the tab's kept-alive state —
/// AIScreen both checks it on first build and listens for changes.
final pendingJeffPromptProvider = StateProvider<String?>((_) => null);
