import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:rxdart/rxdart.dart';

import 'analytics_service.dart';

/// What the app says while the API is in maintenance: its own words, not
/// the maintenance page's (which says the stations "will be back soon",
/// while they keep playing). The Apple TV app says the same.
abstract final class MaintenanceCopy {
  static const title = 'Radio Creștin este în mentenanță';
  static const body = 'De obicei, posturile se aud în continuare, dar unele '
      'părți ale aplicației s-ar putea să nu funcționeze o vreme.';
}

/// Whether the API is in maintenance, as its answers say.
///
/// During a planned server upgrade Cloudflare answers for the API, and for
/// the HLS origin, from a static page: a GET gets `404` with a JSON body
/// (`error: "maintenance"`), a POST or OPTIONS an empty `405`; every answer
/// carries `X-Maintenance`.
///
/// Set by the first maintenance answer ([isMaintenanceAnswer]), cleared by
/// the first normal one (a `2xx` or `304`). While it is set the app plays
/// the stations' own streams instead of the origin's HLS, shows its notice,
/// and hides what needs the API: songs, listeners, reviews.
class ApiMaintenance {
  ApiMaintenance._();

  static final ApiMaintenance instance = ApiMaintenance._();

  /// Whether the API is in maintenance now.
  final BehaviorSubject<bool> active = BehaviorSubject<bool>.seeded(false);

  /// Whether the notice shows: the API is in maintenance and the listener
  /// has not closed it during this maintenance.
  final BehaviorSubject<bool> noticeShown = BehaviorSubject<bool>.seeded(false);

  bool get isActive => active.value;

  /// Closes the notice for the rest of this maintenance.
  void closeNotice() => noticeShown.add(false);

  /// Whether an answer, from its [status], [headers] (lower-case names, as
  /// `package:http` gives them) and [body], is the maintenance page's.
  ///
  /// The body says so (`error: "maintenance"`, or a GraphQL error whose
  /// `extensions.maintenance` is true), or the `X-Maintenance` header does
  /// on an error status (a POST's empty `405`). A failure without either,
  /// a timeout or a bare `5xx`, is an ordinary outage, never maintenance.
  static bool isMaintenanceAnswer({
    required int status,
    required Map<String, String> headers,
    required List<int> body,
  }) {
    if (status < 400) return false;
    if (headers.containsKey('x-maintenance')) return true;
    final json = _jsonObject(body);
    if (json == null) return false;
    if (json['error'] == 'maintenance') return true;
    final errors = json['errors'];
    return errors is List &&
        errors.any((error) =>
            error is Map &&
            error['extensions'] is Map &&
            (error['extensions'] as Map)['maintenance'] == true);
  }

  /// Notes an API answer; returns whether it is the maintenance page's. An
  /// answer that is neither normal nor maintenance (an error, a `404` of an
  /// endpoint) changes nothing.
  bool observe({
    required int status,
    required Map<String, String> headers,
    List<int> body = const [],
  }) {
    final maintenance =
        isMaintenanceAnswer(status: status, headers: headers, body: body);
    if (maintenance) {
      _set(true);
    } else if (_isNormal(status)) {
      _set(false);
    }
    return maintenance;
  }

  /// [observe] for a whole [response].
  bool observeResponse(http.Response response) => observe(
        status: response.statusCode,
        headers: response.headers,
        body: response.bodyBytes,
      );

  static bool _isNormal(int status) =>
      (status >= 200 && status < 300) || status == 304;

  void _set(bool inMaintenance) {
    if (inMaintenance == isActive) return;
    debugPrint('ApiMaintenance: ${inMaintenance ? 'started' : 'ended'}');
    AnalyticsService.instance
        .log(inMaintenance ? 'api maintenance' : 'api maintenance ended');
    active.add(inMaintenance);
    noticeShown.add(inMaintenance);
  }

  /// [body] as a JSON object, or null. Only small bodies are read: the
  /// maintenance page's is under 2 KB.
  static Map<String, Object?>? _jsonObject(List<int> body) {
    if (body.isEmpty || body.length > 64 * 1024) return null;
    try {
      final decoded = jsonDecode(utf8.decode(body, allowMalformed: true));
      return decoded is Map<String, Object?> ? decoded : null;
    } on FormatException {
      return null;
    }
  }

  /// Back to no maintenance, for a test.
  @visibleForTesting
  void reset() => _set(false);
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
