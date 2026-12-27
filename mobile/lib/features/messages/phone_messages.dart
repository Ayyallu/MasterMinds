import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';

typedef MessageData = Map<String, Object?>;
typedef ShownMessage = ({String title, String body, MessageData data});

/// Messages from the server through Firebase (US-104).
abstract interface class PhoneMessages {
  /// False for a build without the Firebase settings: nothing of it is shown.
  bool get available;

  /// [onOpened] gets a tapped message, also the one that started the app;
  /// [onArrived] one that came while the app was open, which the phone does
  /// not show by itself.
  Future<void> start({
    required void Function(MessageData data) onOpened,
    required void Function(ShownMessage message) onArrived,
  });

  /// The id under which the server reaches this phone.
  Future<String> register();

  /// Also ends what the server could not be told about, without a connection.
  Future<void> unregister();
}

/// Set when building, like the website's address (docs/MOBILE_RELEASE.md).
/// They name the Firebase project and are not secret.
const _apiKey = String.fromEnvironment('FIREBASE_API_KEY');
const _appId = String.fromEnvironment('FIREBASE_APP_ID');
const _senderId = String.fromEnvironment('FIREBASE_SENDER_ID');
const _projectId = String.fromEnvironment('FIREBASE_PROJECT_ID');

class FirebasePhoneMessages implements PhoneMessages {
  Future<void>? _started;

  @override
  bool get available => !kIsWeb && _apiKey != '' && _appId != '' && _senderId != '' && _projectId != '';

  Future<void> _initialize() => _started ??= Firebase.initializeApp(
    options: const FirebaseOptions(
      apiKey: _apiKey,
      appId: _appId,
      messagingSenderId: _senderId,
      projectId: _projectId,
    ),
  );

  @override
  Future<void> start({
    required void Function(MessageData data) onOpened,
    required void Function(ShownMessage message) onArrived,
  }) async {
    if (!available) return;
    await _initialize();
    FirebaseMessaging.onMessageOpenedApp.listen((message) => onOpened(message.data));
    FirebaseMessaging.onMessage.listen((message) {
      if (message.notification case final shown?) {
        onArrived((title: shown.title ?? '', body: shown.body ?? '', data: message.data));
      }
    });
    if (await FirebaseMessaging.instance.getInitialMessage() case final message?) onOpened(message.data);
  }

  @override
  Future<String> register() async {
    await _initialize();
    final messaging = FirebaseMessaging.instance;
    final device = messaging.onRegistered.first.timeout(const Duration(seconds: 30));
    await Future.wait<void>([messaging.register(), device], eagerError: true);
    return device;
  }

  @override
  Future<void> unregister() async {
    if (!available) return;
    await _initialize();
    await FirebaseMessaging.instance.unregister();
  }
}
