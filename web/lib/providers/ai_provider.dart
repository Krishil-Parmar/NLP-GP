import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../repositories/ai_repository.dart';
import '../services/api/api_client.dart';

final aiRepositoryProvider = Provider<AiRepository>(
  (ref) => ApiAiRepository(ref.watch(apiClientProvider)),
);
