import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:rxdart/rxdart.dart';

import 'analytics_service.dart';

/// What the API's maintenance page says, while the servers are upgraded.
///
/// During a planned server upgrade Cloudflare answers for the API, and for
/// the HLS origin, from a static page: a GET gets `404` with a JSON body
/// (`error: "maintenance"`, the text in `message` and `messages.<lang>`),
/// a POST or OPTIONS an empty `405`; every answer carries `X-Maintenance`.
@immutable
class MaintenanceNotice {
  const MaintenanceNotice({this.message, this.messages = const {}});

  /// Said when the answer carries no text of its own (a POST's `405`).
  static const builtInText = 'Serverele Radio Creștin sunt în mentenanță. '
      'Revin în curând — îți mulțumim pentru răbdare.';

  /// The page's own text, in its default language (Romanian).
  final String? message;

  /// The page's text by language code (`ro`, `en`).
  final Map<String, String> messages;

  /// What the app shows, in [language] (the app speaks Romanian): the
  /// page's text in that language, else its default one, else ours.
  String text([String language = 'ro']) =>
      messages[language] ?? message ?? builtInText;

  /// The maintenance page's answer, read from its [status], [headers]
  /// (lower-case names, as `package:http` gives them) and [body]; null for
  /// any other answer.
  ///
  /// The body says so (`error: "maintenance"`, or a GraphQL error whose
  /// `extensions.maintenance` is true), or the `X-Maintenance` header does
  /// on an error status (a POST's empty `405`). A failure without either,
  /// a timeout or a bare `5xx`, is an ordinary outage, never maintenance.
  static MaintenanceNotice? read({
    required int status,
    required Map<String, String> headers,
    required List<int> body,
  }) {
    if (status < 400) return null;
    final json = _jsonObject(body);
    if (json != null && _saysMaintenance(json)) return _fromJson(json);
    if (headers.containsKey('x-maintenance')) return const MaintenanceNotice();
    return null;
  }

  static bool _saysMaintenance(Map<String, Object?> json) {
    if (json['error'] == 'maintenance') return true;
    final errors = json['errors'];
    return errors is List &&
        errors.any((error) =>
            error is Map &&
            error['extensions'] is Map &&
            (error['extensions'] as Map)['maintenance'] == true);
  }

  static MaintenanceNotice _fromJson(Map<String, Object?> json) {
    final messages = json['messages'];
    return MaintenanceNotice(
      message: _text(json['message']),
      messages: {
        if (messages is Map)
          for (final MapEntry(:key, :value) in messages.entries)
            if (_text(value) case final text?) '$key': text,
      },
    );
  }

  static String? _text(Object? value) =>
      value is String && value.trim().isNotEmpty ? value.trim() : null;

  /// [body] as a JSON object, or null. Only small bodies are read: the
  /// maintenance page's is under 2 KB.
  static Map<String, Object?>? _jsonObject(List<int> body) {
    if (body.isEmpty || body.length > _maxBodyBytes) return null;
    try {
      final decoded = jsonDecode(utf8.decode(body, allowMalformed: true));
      return decoded is Map<String, Object?> ? decoded : null;
    } on FormatException {
      return null;
    }
  }

  static const _maxBodyBytes = 64 * 1024;

  @override
  bool operator ==(Object other) =>
      other is MaintenanceNotice &&
      other.message == message &&
      mapEquals(other.messages, messages);

  @override
  int get hashCode => Object.hash(
      message,
      Object.hashAll(messages.entries
          .map((entry) => Object.hash(entry.key, entry.value))));
}

/// Whether the API is in maintenance, as its answers say.
///
/// Set by the first maintenance answer ([MaintenanceNotice.read]), cleared
/// by the first normal one (a `2xx` or `304`). While it is set the app
/// plays the stations' own streams instead of the origin's HLS, shows the
/// notice, and hides what needs the API: songs, listeners, reviews.
class ApiMaintenance {
  ApiMaintenance._();

  static final ApiMaintenance instance = ApiMaintenance._();

  /// The notice while the API is in maintenance; null otherwise.
  final BehaviorSubject<MaintenanceNotice?> notice =
      BehaviorSubject<MaintenanceNotice?>.seeded(null);

  bool get isActive => notice.value != null;

  /// Notes an API answer; returns its notice when it is the maintenance
  /// page's. An answer that is neither normal nor maintenance (an error, a
  /// `404` of an endpoint) changes nothing.
  MaintenanceNotice? observe({
    required int status,
    required Map<String, String> headers,
    List<int> body = const [],
  }) {
    final found =
        MaintenanceNotice.read(status: status, headers: headers, body: body);
    if (found != null) {
      _set(found);
    } else if (_isNormal(status)) {
      _set(null);
    }
    return found;
  }

  /// [observe] for a whole [response].
  MaintenanceNotice? observeResponse(http.Response response) => observe(
        status: response.statusCode,
        headers: response.headers,
        body: response.bodyBytes,
      );

  static bool _isNormal(int status) =>
      (status >= 200 && status < 300) || status == 304;

  void _set(MaintenanceNotice? next) {
    final previous = notice.value;
    if (previous == next) return;
    if ((previous == null) != (next == null)) {
      debugPrint('ApiMaintenance: ${next == null ? 'ended' : 'started'}');
      AnalyticsService.instance
          .log(next == null ? 'api maintenance ended' : 'api maintenance');
    }
    notice.add(next);
  }

  /// Back to no maintenance, for a test.
  @visibleForTesting
  void reset() => notice.add(null);
}

/// An API client that tells [ApiMaintenance] what the API answers.
///
/// Wraps the client the app's API calls share. An error answer's body is
/// read here (it is small) to recognise the maintenance page, and handed
/// on unchanged.
class MaintenanceAwareClient extends http.BaseClient {
  MaintenanceAwareClient(this._inner);

  final http.Client _inner;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final response = await _inner.send(request);
    final status = response.statusCode;
    if (status < 400) {
      ApiMaintenance.instance
          .observe(status: status, headers: response.headers);
      return response;
    }
    final body = await response.stream.toBytes();
    ApiMaintenance.instance
        .observe(status: status, headers: response.headers, body: body);
    return http.StreamedResponse(
      http.ByteStream.fromBytes(body),
      status,
      contentLength: body.length,
      request: response.request,
      headers: response.headers,
      isRedirect: response.isRedirect,
      persistentConnection: response.persistentConnection,
      reasonPhrase: response.reasonPhrase,
    );
  }

  @override
  void close() => _inner.close();
}
