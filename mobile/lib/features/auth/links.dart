import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'session.dart';

/// Links from emails that open the app instead of the website (US-69). The
/// paths must be the same in `AndroidManifest.xml` and in the website's
/// `frontend/lib/appLinks.ts`; everything else stays with the browser.
class Links {
  Links(this._website);
  final Uri _website;

  String? _token;
  int _count = 0;

  /// The one-time code of the last password or invitation link. It is given once and is
  /// never part of an address in the app, so it is in no history or log.
  String? takeToken() {
    final token = _token;
    _token = null;
    return token;
  }

  /// The place in the app for a link; the home screen for an unknown page or
  /// another site, which is never opened.
  String open(Uri link) {
    if (!link.isScheme(_website.scheme) || link.origin != _website.origin) return '/start';
    final query = link.queryParameters;
    if (link.path case '/reset-password' || '/invite') {
      _token = query['token'];
      return '/login${link.path}?link=${++_count}';
    }
    final next = link.path == '/login' ? Uri.tryParse(query['next'] ?? '') : link;
    return '${Uri(path: link.path == '/login' ? '/login' : '/start', queryParameters: {'link': '1', 'from': ?_page(next?.path ?? ''), 'college': ?query['college']})}';
  }
}

/// The app's screen for a page of the website.
String? _page(String path) => switch (path) {
  '/student' => '/student',
  '/admin' => '/staff',
  // The email is about the person's own questions.
  '/admin/questions' => '/staff/questions?mine=true',
  _ => switch (RegExp(r'^/admin/exams/(\d+)(?:/|$)').firstMatch(path)?[1]) {
    final id? => '/staff/exams/$id',
    null => null,
  },
};

final linksProvider = Provider<Links>((ref) => Links(ref.watch(configProvider).website('/')));
