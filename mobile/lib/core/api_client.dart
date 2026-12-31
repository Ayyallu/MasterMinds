import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart' show defaultTargetPlatform, kIsWeb;
import 'package:http/http.dart' as http;

import 'config.dart';
import 'strings.dart';

/// A failed request. [status] is 0 when there was no answer at all.
class ApiException implements Exception {
  const ApiException(this.status, this.message, {this.examLock});
  final int status;
  final String message;

  /// US-124: refused because the student has an exam, until this time if it is
  /// known.
  final ({DateTime? until})? examLock;

  bool get isNetwork => status == 0;

  /// Worth trying again later; says nothing about the request itself.
  bool get isTemporary => const {0, 408, 425, 429}.contains(status) || status >= 500;

  // The message is for people; it never contains the request or its headers.
  @override
  String toString() => 'ApiException($status)';
}

/// An answer of an unexpected shape is a server problem, not a crash.
T readJson<T>(Object? json, T Function(Map<String, Object?>) parse) {
  try {
    return parse(json! as Map<String, Object?>);
  } on Object {
    throw ApiException(0, tr('app.serverError'));
  }
}

/// Like [readJson], for an answer that is a list.
List<T> readJsonList<T>(Object? json, T Function(Map<String, Object?>) parse) => readJson({
  'list': json,
}, (j) => [for (final e in j['list']! as List<Object?>) parse(e! as Map<String, Object?>)]);

/// A file to upload, with the other fields of its form.
typedef Upload = ({String name, List<int> bytes, Map<String, String> fields});

/// The version in `pubspec.yaml`.
const appVersion = '0.1.0';

/// Sends JSON or a file to the MasterMinds API. With `raw` the answer is a
/// file, returned as its bytes. It never retries by itself and never
/// logs: requests carry passwords and tokens.
class ApiClient {
  ApiClient(this.config, this._http, {this.timeout = const Duration(seconds: 30)});

  final AppConfig config;
  final http.Client _http;
  final Duration timeout;

  Future<Object?> get(String path, {Map<String, String>? query, String? token}) =>
      send('GET', path, query: query, token: token);

  Future<Object?> post(String path, {Object? body, String? token}) =>
      send('POST', path, body: body, token: token);

  Future<Object?> send(
    String method,
    String path, {
    Map<String, String>? query,
    Object? body,
    String? token,
    String? refreshCookie,
    Duration? timeout,
    Upload? file,
    bool raw = false,
  }) async {
    final uri = config.api(path, query);
    final http.BaseRequest request;
    if (file != null) {
      request = http.MultipartRequest(method, uri)
        ..fields.addAll(file.fields)
        ..files.add(http.MultipartFile.fromBytes('file', file.bytes, filename: file.name));
    } else if (body != null) {
      request = http.Request(method, uri)
        ..headers['Content-Type'] = 'application/json'
        ..body = jsonEncode(body);
    } else {
      request = http.Request(method, uri);
    }
    request
      ..followRedirects =
          false // never carry a token to another address
      ..headers['Accept'] = raw ? '*/*' : 'application/json';
    // Shown to College Admins as the device of an exam attempt (US-77).
    if (!kIsWeb) {
      request.headers['User-Agent'] = 'MasterMinds app/$appVersion (${defaultTargetPlatform.name})';
    }
    if (token != null) request.headers['Authorization'] = 'Bearer $token';
    if (refreshCookie != null) request.headers['Cookie'] = 'mm_refresh=$refreshCookie';

    final http.Response response;
    try {
      response = await _http.send(request).then(http.Response.fromStream).timeout(timeout ?? this.timeout);
    } on Exception {
      // No connection, a refused certificate, a reset or a timeout.
      throw ApiException(0, tr('app.network'));
    }

    if (raw && response.statusCode == 200) return response.bodyBytes;

    Object? data;
    try {
      final text = utf8.decode(response.bodyBytes);
      data = text.isEmpty ? null : jsonDecode(text);
    } on FormatException {
      // Not our API, for example a Wi-Fi sign-in page.
      throw ApiException(response.statusCode >= 400 ? response.statusCode : 0, tr('app.serverError'));
    }
    if (response.statusCode >= 200 && response.statusCode < 300) return data;
    throw ApiException(
      response.statusCode,
      _detail(data) ?? tr('app.serverError'),
      examLock: switch (data) {
        {'locked': true, 'locked_until': final until} => (until: DateTime.tryParse('${until ?? ''}')),
        _ => null,
      },
    );
  }

  /// FastAPI sends `detail` as a text, or as a list of field errors.
  static String? _detail(Object? data) {
    if (data case {'detail': final String text} when text.isNotEmpty) return text;
    if (data case {'detail': final List<Object?> errors}) {
      final messages = [
        for (final e in errors)
          if (e case {'msg': final String msg}) msg,
      ];
      if (messages.isNotEmpty) return messages.join('\n');
    }
    return null;
  }
}

/// A key for a request that may be sent twice but must be done once.
String newRequestKey() {
  final random = Random.secure();
  return List.generate(24, (_) => random.nextInt(16).toRadixString(16)).join();
}
