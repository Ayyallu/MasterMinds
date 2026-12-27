import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'core/config.dart';
import 'core/crash.dart';
import 'core/storage.dart';
import 'features/auth/session.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  useSafeCrashReports();
  final AppConfig config;
  try {
    config = AppConfig.fromEnvironment();
  } on ConfigError catch (e) {
    runApp(BuildProblem(e.message));
    return;
  }
  final settings = await PrefsLocalSettings.open();
  runApp(
    ProviderScope(
      // Riverpod repeats failed providers by itself; requests must not be
      // repeated without the user (sign-in is limited).
      retry: (_, _) => null,
      overrides: [configProvider.overrideWithValue(config), settingsProvider.overrideWithValue(settings)],
      child: const MasterMindsApp(),
    ),
  );
}
