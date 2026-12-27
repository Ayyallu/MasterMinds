import 'package:flutter/foundation.dart';

/// What may be written down about a crash: the kind of error and where in the
/// code. Never its message, which can contain names, answers, chat text or
/// addresses with tokens (US-102). There is no crash service in the app.
String crashReport(Object error, StackTrace? stack) =>
    '${error.runtimeType}\n${(stack ?? StackTrace.empty).toString().split('\n').take(20).join('\n')}';

/// Only release builds: while developing, the full error is needed.
void useSafeCrashReports({bool release = kReleaseMode, void Function(String)? write}) {
  if (!release) return;
  final log = write ?? debugPrint;
  FlutterError.onError = (details) => log(crashReport(details.exception, details.stack));
  PlatformDispatcher.instance.onError = (error, stack) {
    log(crashReport(error, stack));
    return true;
  };
}
