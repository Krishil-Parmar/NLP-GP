// Jeff, standalone: Velm's real chat screen against the local demo server.
//
//   flutter run -d chrome --web-port 5173
//
// The screen, its widgets, models, providers and repositories are copied from
// Velm-Main `apps/mobile` unchanged. Only the API client (no auth, fetch-based
// streaming) and this entrypoint are new. Point it at another server with
// `--dart-define=API_BASE_URL=http://host:port`.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'providers/jeff_insights_provider.dart';
import 'screens/ai_screen.dart';
import 'theme/app_theme.dart';
import 'widgets/ai/insight_cards.dart';

void main() {
  runApp(const ProviderScope(child: JeffApp()));
}

class JeffApp extends StatelessWidget {
  const JeffApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Jeff',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      darkTheme: AppTheme.dark,
      themeMode: ThemeMode.system,
      home: const _DemoShell(),
    );
  }
}

/// In Velm, Jeff's proactive insight cards live on the Home dashboard, and a
/// tap hands the card's question to the Jeff tab through
/// `pendingJeffPromptProvider`, which `AIScreen` listens for. The demo has no
/// Home, so the strip sits above the chat and uses the same handoff. It
/// collapses to nothing once every card is acted on or dismissed.
class _DemoShell extends ConsumerWidget {
  const _DemoShell();

  /// `InsightCards` sizes each card at 76% of the window, a phone layout. On a
  /// desktop window that is a 970px card, so the strip is told the window is
  /// phone-width instead of editing the copied widget.
  static const double _cardViewportWidth = 420;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hasCards = ref.watch(jeffInsightsProvider).valueOrNull?.isNotEmpty ?? false;
    final mq = MediaQuery.of(context);
    final theme = Theme.of(context);

    return Scaffold(
      body: Column(
        children: [
          if (hasCards)
            DecoratedBox(
              decoration: BoxDecoration(
                border: Border(bottom: BorderSide(color: theme.dividerColor)),
              ),
              child: SafeArea(
                bottom: false,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(20, 12, 0, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Jeff noticed', style: theme.textTheme.labelLarge),
                      const SizedBox(height: 8),
                      MediaQuery(
                        data: mq.copyWith(
                          size: Size(_cardViewportWidth, mq.size.height),
                        ),
                        child: InsightCards(
                          padding: EdgeInsets.zero,
                          onAskJeff: (prompt) => ref
                              .read(pendingJeffPromptProvider.notifier)
                              .state = prompt,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          // MediaQuery.removePadding: the band above already consumed the top
          // safe area, so the chat must not inset for it a second time.
          Expanded(
            child: MediaQuery.removePadding(
              context: context,
              removeTop: hasCards,
              child: const AIScreen(),
            ),
          ),
        ],
      ),
    );
  }
}
