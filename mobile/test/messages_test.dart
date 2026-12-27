// US-104: messages from the server.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/messages/messages.dart';
import 'package:masterminds_app/features/messages/phone_messages.dart';
import 'package:masterminds_app/features/staff/exam_detail.dart';
import 'package:masterminds_app/features/exam/result_screen.dart';
import 'package:material_ui/material_ui.dart';

import 'exam_test.dart' show ExamServer;
import 'staff_support.dart' show staffApp, tapOn;
import 'support.dart';

const _device = 'PUT /auth/me/push-device';

class FakeMessages implements PhoneMessages {
  FakeMessages({this.available = true});
  @override
  final bool available;
  bool fails = false;
  int registered = 0;
  int unregistered = 0;
  MessageData? launchedBy;
  late void Function(MessageData) tap;
  late void Function(ShownMessage) arrive;

  @override
  Future<void> start({
    required void Function(MessageData data) onOpened,
    required void Function(ShownMessage message) onArrived,
  }) async {
    tap = onOpened;
    arrive = onArrived;
    if (launchedBy case final data?) onOpened(data);
  }

  @override
  Future<String> register() async {
    if (fails) throw Exception('no Firebase');
    registered++;
    return 'phone-1';
  }

  @override
  Future<void> unregister() async => unregistered++;
}

MessageData _data(String kind, {int user = 7, Map<String, Object?> more = const {}}) => {
  'user': '$user',
  'college': '1',
  'kind': kind,
  'exam': '3',
  ...more,
};

ShownMessage _message({int user = 7}) =>
    (title: 'Unit test', body: 'Your result is ready.', data: _data('results_published', user: user));

(TestApp, FakeMessages) _setUp({TestApp? on, String? saved, bool available = true}) {
  final app = on ?? (TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r'));
  final messages = FakeMessages(available: available);
  app.settings.messages = saved;
  app.phone.isAllowed = saved != null;
  app.api.on[_device] = (_) => (204, null);
  app.overrides.add(phoneMessagesProvider.overrideWithValue(messages));
  return (app, messages);
}

String _choice({int user = 7, List<String> kinds = const ['results'], String? device = 'phone-1'}) =>
    jsonEncode({'user': user, 'kinds': kinds, 'device': device});

Finder _switch(String label) => find.widgetWithText(SwitchListTile, label);

void main() {
  testWidgets('nothing is registered until a kind is chosen', (tester) async {
    final (app, messages) = _setUp();
    await app.start(tester);
    expect(messages.registered, 0);
    expect(app.phone.asked, 0);
    await app.go(tester, '/student/profile');
    await tapOn(tester, _switch('Results'));
    expect(app.phone.asked, 1);
    expect(app.api.bodyOf(_device), {
      'device_id': 'phone-1',
      'kinds': ['results'],
      'language': 'en',
    });
    await tapOn(tester, _switch('New and moved exams'));
    expect(app.api.bodyOf(_device)['kinds'], unorderedEquals(['exams', 'results']));

    await tapOn(tester, _switch('Results'));
    await tapOn(tester, _switch('New and moved exams'));
    expect(app.api.bodyOf(_device)['kinds'], isEmpty);
    expect(messages.unregistered, 1);
  });

  testWidgets('a choice that did not reach the server is not shown as made', (tester) async {
    final (app, messages) = _setUp();
    await app.start(tester);
    await app.go(tester, '/student/profile');
    messages.fails = true;
    await tapOn(tester, _switch('Results'));
    expect(find.text('Messages could not be turned on. Please try again.'), findsOneWidget);
    expect(tester.widget<SwitchListTile>(_switch('Results')).value, isFalse);

    messages.fails = false;
    app.api.on[_device] = (_) => (503, {'detail': 'busy'});
    await tapOn(tester, _switch('Results'));
    expect(tester.widget<SwitchListTile>(_switch('Results')).value, isFalse);
    expect(tester.widget<SwitchListTile>(_switch('Results')).onChanged, isNotNull);
  });

  testWidgets('says when the phone does not show them', (tester) async {
    final (app, _) = _setUp();
    app.phone.answer = false;
    await app.start(tester);
    await app.go(tester, '/student/profile');
    await tapOn(tester, _switch('Results'));
    await tapOn(tester, find.text('Open settings'));
    expect(app.phone.settingsOpened, 1);
  });

  testWidgets('a build without Firebase shows nothing about messages', (tester) async {
    final (app, _) = _setUp(available: false);
    await app.start(tester);
    await app.go(tester, '/student/profile');
    expect(find.text('Messages on this phone'), findsNothing);
  });

  testWidgets('the phone registers again at every start, and signing out ends it', (tester) async {
    final (app, messages) = _setUp(saved: _choice());
    await app.start(tester);
    expect(messages.registered, 1);
    expect(app.api.bodyOf(_device)['kinds'], ['results']);
    await tapOn(tester, find.byTooltip('Sign out'));
    if (find.byType(AlertDialog).evaluate().isNotEmpty) {
      await tester.tap(find.widgetWithText(FilledButton, 'Sign out'));
      await tester.pumpAndSettle();
    }
    expect(app.api.bodyOf('POST /auth/logout')['push_device'], 'phone-1');
    expect(messages.unregistered, 1);
    final saved = jsonDecode(app.settings.messages!) as Map<String, Object?>;
    expect(saved['device'], isNull);
    expect(saved['kinds'], ['results']); // the choice is there for the next time
    messages.arrive(_message());
    await tester.pumpAndSettle();
    expect(app.phone.shown, isEmpty);
  });

  testWidgets('somebody else on this phone gets none of the messages of the person before', (tester) async {
    final (app, messages) = _setUp(saved: _choice(user: 8));
    await app.start(tester);
    expect(app.api.bodyOf(_device)['kinds'], isEmpty);
    expect(messages.registered, 0);
    expect(messages.unregistered, 1);
    messages.arrive(_message(user: 8));
    await tester.pumpAndSettle();
    expect(app.phone.shown, isEmpty);
  });

  testWidgets('a message opens the result, also when it started the app', (tester) async {
    final (app, messages) = _setUp(saved: _choice());
    messages.launchedBy = _data('results_published', more: {'attempt': '21'});
    await app.start(tester);
    expect(find.byType(ResultScreen), findsOneWidget);
  });

  testWidgets('a message for somebody else opens nothing', (tester) async {
    final (app, messages) = _setUp(saved: _choice());
    await app.start(tester);
    messages.tap(_data('results_published', user: 8, more: {'attempt': '21'}));
    await tester.pumpAndSettle();
    expect(find.byType(ResultScreen), findsNothing);
  });

  testWidgets('a message about an approval opens the exam', (tester) async {
    final (app, messages) = _setUp(
      on: staffApp('institution_admin'),
      saved: _choice(kinds: ['approvals']),
    );
    await app.start(tester);
    messages.tap(_data('exam_waiting'));
    await tester.pumpAndSettle();
    expect(find.byType(ExamDetailScreen), findsOneWidget);
    await app.go(tester, '/staff/settings');
    expect(_switch('Exams to approve and decisions'), findsOneWidget);
    expect(_switch('Results'), findsNothing);
  });

  testWidgets('a message that comes while the app is open is shown, and opens its page', (tester) async {
    final (app, messages) = _setUp(saved: _choice());
    await app.start(tester);
    messages.arrive((
      title: 'Unit test',
      body: 'Ready',
      data: _data('results_published', more: {'attempt': '21'}),
    ));
    await tester.pumpAndSettle();
    expect(app.phone.shown.single.title, 'Unit test');
    app.phone.tap(app.phone.shown.single.payload);
    await tester.pumpAndSettle();
    expect(find.byType(ResultScreen), findsOneWidget);
  });

  testWidgets('nothing is shown during an exam; it comes afterwards', (tester) async {
    final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
    final server = ExamServer(app)..started = true;
    final (_, messages) = _setUp(on: app, saved: _choice());
    await app.start(tester);
    await app.go(tester, '/student/attempts/21');
    messages.arrive(_message());
    messages.tap(_data('exam_scheduled'));
    await tester.pump(const Duration(seconds: 1));
    expect(app.phone.shown, isEmpty);
    expect(find.textContaining('Question'), findsWidgets);
    server.status = 'submitted';
    await app.go(tester, '/student');
    expect(app.phone.shown, hasLength(1));
  });
}
