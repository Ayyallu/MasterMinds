import 'package:flutter/widgets.dart';

import 'app_messages.dart';
import 'messages.g.dart';

/// The languages of the website (`frontend/lib/i18n.ts`), by their own names.
const languageNames = {'en': 'English', 'hi': 'हिन्दी', 'ur': 'اردو', 'es': 'Español'};

/// The language on screen; set by `LanguageController` only.
String currentLanguage = 'en';

/// A text in [language], else in English. Keys and texts are the website's;
/// keys that exist only in the app start with `app.`.
String translate(String language, String key, [Map<String, String> args = const {}]) {
  String? find(String l) => appMessages[l]?[key] ?? websiteMessages[l]?[key];
  final text = find(language) ?? find('en');
  assert(text != null, 'No text for $key');
  // One pass, so that a value containing "{...}" is shown as it is.
  return (text ?? '').replaceAllMapped(RegExp(r'\{(\w+)\}'), (m) => args[m[1]] ?? m[0]!);
}

/// For code outside `build`. Widgets use `context.tr`, which draws them again
/// when the language changes.
String tr(String key, [Map<String, String> args = const {}]) => translate(currentLanguage, key, args);

extension Translate on BuildContext {
  String tr(String key, [Map<String, String> args = const {}]) =>
      translate(Localizations.localeOf(this).languageCode, key, args);
}
