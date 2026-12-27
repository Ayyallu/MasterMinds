import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:timezone/timezone.dart' as tz;

import '../../core/strings.dart';

/// The phone's own notifications.
abstract interface class PhoneReminders {
  /// Never asks for permission. [onOpened] gets the payload of a tapped
  /// notification, also of the one that started the app.
  Future<void> start(void Function(String payload) onOpened);

  Future<bool> allowed();
  Future<bool> askPermission();
  Future<void> openSettings();

  /// Whether the phone shows them at the minute. Android may otherwise be up
  /// to an hour late.
  Future<bool> onTime();
  Future<void> askOnTime();

  Future<List<int>> planned();
  Future<void> plan({
    required int id,
    required DateTime at,
    required String title,
    required String body,
    required String payload,
    required bool onTime,
  });
  Future<void> cancel(int id);

  /// Shows a message from the server now (US-104).
  Future<void> show({required String title, required String body, required String payload});

  /// Planned and shown ones.
  Future<void> cancelAll();
}

class LocalPhoneReminders implements PhoneReminders {
  /// Also in AndroidManifest.xml and in `backend/app/push.py`.
  static const _messages = 'messages';

  final _plugin = FlutterLocalNotificationsPlugin();

  AndroidFlutterLocalNotificationsPlugin? get _android =>
      _plugin.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
  IOSFlutterLocalNotificationsPlugin? get _ios =>
      _plugin.resolvePlatformSpecificImplementation<IOSFlutterLocalNotificationsPlugin>();

  @override
  Future<void> start(void Function(String payload) onOpened) async {
    void opened(NotificationResponse? response) {
      if (response?.payload case final payload?) onOpened(payload);
    }

    await _plugin.initialize(
      settings: const InitializationSettings(
        android: AndroidInitializationSettings('ic_reminder'),
        iOS: DarwinInitializationSettings(
          requestAlertPermission: false,
          requestSoundPermission: false,
          requestBadgePermission: false,
        ),
      ),
      onDidReceiveNotificationResponse: opened,
    );
    // The phone shows messages from the server in it (US-104).
    await _android?.createNotificationChannel(
      AndroidNotificationChannel(_messages, tr('app.messages'), importance: Importance.high),
    );
    final launch = await _plugin.getNotificationAppLaunchDetails();
    if (launch?.didNotificationLaunchApp ?? false) opened(launch!.notificationResponse);
  }

  @override
  Future<bool> allowed() async =>
      await _android?.areNotificationsEnabled() ?? (await _ios?.checkPermissions())?.isEnabled ?? false;

  @override
  Future<bool> askPermission() async =>
      await _android?.requestNotificationsPermission() ??
      await _ios?.requestPermissions(alert: true, sound: true) ??
      false;

  @override
  Future<void> openSettings() async {
    if (!kIsWeb) await _plugin.openAppNotificationSettings();
  }

  @override
  Future<bool> onTime() async => await _android?.canScheduleExactNotifications() ?? true;

  @override
  Future<void> askOnTime() async => _android?.requestExactAlarmsPermission();

  @override
  Future<List<int>> planned() async => [
    for (final request in await _plugin.pendingNotificationRequests()) request.id,
  ];

  @override
  Future<void> plan({
    required int id,
    required DateTime at,
    required String title,
    required String body,
    required String payload,
    required bool onTime,
  }) => _plugin.zonedSchedule(
    id: id,
    // A moment in time: it stays right when the phone changes its zone.
    scheduledDate: tz.TZDateTime.from(at, tz.UTC),
    title: title,
    body: body,
    payload: payload,
    notificationDetails: NotificationDetails(
      android: AndroidNotificationDetails(
        'exam_reminders',
        tr('app.reminders'),
        importance: Importance.high,
        priority: Priority.high,
      ),
      iOS: const DarwinNotificationDetails(),
    ),
    androidScheduleMode: onTime
        ? AndroidScheduleMode.exactAllowWhileIdle
        : AndroidScheduleMode.inexactAllowWhileIdle,
  );

  @override
  Future<void> show({required String title, required String body, required String payload}) => _plugin.show(
    id: 0x40000000 + payload.hashCode % 0x3fffffff, // the same message once, next to the reminders
    title: title,
    body: body,
    payload: payload,
    notificationDetails: NotificationDetails(
      android: AndroidNotificationDetails(
        _messages,
        tr('app.messages'),
        importance: Importance.high,
        priority: Priority.high,
      ),
      iOS: const DarwinNotificationDetails(),
    ),
  );

  @override
  Future<void> cancel(int id) => _plugin.cancel(id: id);

  @override
  Future<void> cancelAll() => _plugin.cancelAll();
}

/// Errors of the phone's notification service. Exams work without it.
bool isPhoneError(Object error) =>
    error is PlatformException ||
    error is ArgumentError || // the time has just passed
    error is MissingPluginException ||
    error is UnimplementedError;
