// US-102: data on the phone. The finished Android app is checked by
// tool/check_apk.sh; the app switcher's picture needs a real phone.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/crash.dart';

Iterable<File> _files(String dir, String end) =>
    Directory(dir).listSync(recursive: true).whereType<File>().where((f) => f.path.endsWith(end));

void main() {
  test('a crash report has the place, never the content', () {
    late String report;
    try {
      throw const FormatException('Test Student https://mm.example/reset-password?token=abc');
    } on Exception catch (e, stack) {
      report = crashReport(e, stack);
    }
    expect(report, contains('FormatException'));
    expect(report, contains('privacy_test.dart'));
    expect(report, isNot(contains('Student')));
    expect(report, isNot(contains('token')));
  });

  test('Android asks only for the network and reminders, and keeps nothing in backups', () {
    final manifest = File('android/app/src/main/AndroidManifest.xml').readAsStringSync();
    expect(
      [for (final m in RegExp('uses-permission[^>]*name="([^"]+)"').allMatches(manifest)) m[1]],
      [
        for (final p in ['INTERNET', 'RECEIVE_BOOT_COMPLETED', 'SCHEDULE_EXACT_ALARM'])
          'android.permission.$p',
      ],
    );
    expect(manifest, contains('android:allowBackup="false"'));
    expect(manifest, contains('android:usesCleartextTraffic="false"'));
  });

  test('iOS asks for nothing and keeps its connection rules', () {
    final plist = File('ios/Runner/Info.plist').readAsStringSync();
    expect(plist, isNot(contains('UsageDescription')));
    expect(plist, isNot(contains('NSAppTransportSecurity')));
  });

  test('the code never weakens certificate checks, prints or carries secrets', () {
    for (final file in _files('lib', '.dart')) {
      final code = file.readAsStringSync();
      expect(code, isNot(contains('badCertificateCallback')), reason: file.path);
      expect(code, isNot(contains('HttpOverrides')), reason: file.path);
      expect(code, isNot(matches(RegExp(r'\bprint\('))), reason: file.path);
      expect(code, isNot(matches(RegExp('Proxy-Secret|nvapi-|sk-ant-'))), reason: file.path);
      final settings = [for (final m in RegExp(r"fromEnvironment\('([^']+)'").allMatches(code)) m[1]];
      // The FIREBASE_ ones only name the project and are part of every app
      // that uses Firebase; the key for sending is on the server.
      const known = {
        'API_BASE_URL',
        'dart.vm.product',
        'FIREBASE_API_KEY',
        'FIREBASE_APP_ID',
        'FIREBASE_SENDER_ID',
        'FIREBASE_PROJECT_ID',
      };
      expect(settings.where((s) => !known.contains(s)), isEmpty, reason: file.path);
    }
  });

  test('both systems hide the app in the app switcher', () {
    final android = _files('android/app/src/main/kotlin', '.kt').single.readAsStringSync();
    expect(android, contains('setRecentsScreenshotEnabled(false)'));
    expect(android, contains('FLAG_SECURE'));
    expect(File('ios/Runner/AppDelegate.swift').readAsStringSync(), contains('willDeactivateNotification'));
  });
}
