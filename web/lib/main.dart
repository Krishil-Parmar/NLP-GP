// Jeff, standalone: the figure chat against the local demo server.
//
//   flutter run -d chrome --web-port 5173
//
// Point it at another server with `--dart-define=API_BASE_URL=http://host:port`.
// Run the server with JEFF_MODEL_ID=demo to try the screen without Bedrock.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'screens/jeff_screen.dart';
import 'theme/app_theme.dart';
import 'widgets/figure_chat/figure_style.dart';

void main() {
  runApp(const ProviderScope(child: JeffApp()));
}

class JeffApp extends StatelessWidget {
  const JeffApp({super.key});

  @override
  Widget build(BuildContext context) {
    final base = AppTheme.light;
    return MaterialApp(
      title: 'Jeff',
      debugShowCheckedModeBanner: false,
      // The figure chat is one light design: a grey ground and Bauhaus primaries.
      theme: base.copyWith(
        scaffoldBackgroundColor: FigureColors.ground,
        textTheme: base.textTheme.apply(fontFamily: FigureType.family),
        textSelectionTheme: const TextSelectionThemeData(
          cursorColor: FigureColors.ink,
          selectionColor: Color(0x552340E6),
        ),
      ),
      themeMode: ThemeMode.light,
      home: const JeffScreen(),
    );
  }
}
