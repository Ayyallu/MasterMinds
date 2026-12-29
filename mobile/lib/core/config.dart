/// Where the app finds MasterMinds.
///
/// The app talks to the website's `/api` address, like the browser does, so
/// the server sees each student's own IP address (decision M3 in the stories).
/// Set it when building: `--dart-define=API_BASE_URL=https://your-site/api`.
class AppConfig {
  const AppConfig(this.apiBase);

  final Uri apiBase;

  static const _defined = String.fromEnvironment('API_BASE_URL');

  /// Throws a [ConfigError] rather than ever using an unsafe address.
  factory AppConfig.fromEnvironment({
    String value = _defined,
    bool development = const bool.fromEnvironment('dart.vm.product') == false,
  }) {
    if (value.isEmpty) {
      throw const ConfigError('API_BASE_URL is not set for this build.');
    }
    final uri = Uri.tryParse(value.replaceFirst(RegExp(r'/+$'), ''));
    if (uri == null || uri.host.isEmpty || uri.hasQuery || uri.hasFragment) {
      throw const ConfigError('API_BASE_URL is not a valid address.');
    }
    // Neither Android's nor iOS's own HTTP rules apply to Dart's network
    // code, so the check has to be here.
    final local = const {'localhost', '127.0.0.1', '10.0.2.2'}.contains(uri.host);
    if (uri.scheme != 'https' && !(development && local && uri.scheme == 'http')) {
      throw const ConfigError('API_BASE_URL must start with https://.');
    }
    return AppConfig(uri);
  }

  Uri api(String path, [Map<String, String>? query]) =>
      Uri.parse('$apiBase$path').replace(queryParameters: query);

  /// A page of the website that serves this API; a `?query` stays a query.
  Uri website(String path) {
    final page = Uri.parse(path);
    return apiBase.replace(path: page.path, query: page.hasQuery ? page.query : null);
  }
}

class ConfigError implements Exception {
  const ConfigError(this.message);
  final String message;
  @override
  String toString() => message;
}
