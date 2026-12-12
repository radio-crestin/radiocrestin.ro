import 'dart:convert';
import 'dart:developer' as developer;

import 'package:http/http.dart' as http;
import 'package:radio_crestin/constants.dart';
import 'package:radio_crestin/services/api_maintenance.dart';

/// A review's submission: [field] names the form field an error belongs to
/// (only `email` for now), so the form can show it there;
/// [ReviewService.maintenanceField] when the API is in maintenance.
typedef ReviewResult = ({bool success, String? error, String? field});

class ReviewService {
  /// The [ReviewResult.field] of a review the API's maintenance page
  /// refused: nothing to correct, the reviews come back after.
  static const maintenanceField = 'maintenance';

  /// What a review refused for the maintenance says.
  static const maintenanceError =
      '${MaintenanceCopy.title}: recenzia nu a fost trimisă. '
      'Încearcă din nou mai târziu.';

  static const _genericError =
      'Nu am putut trimite recenzia. Încearcă din nou.';

  static final Uri _reviewsUrl = Uri.parse(CONSTANTS.REVIEWS_URL);
  static final Uri _deleteReviewUrl = Uri.parse('${CONSTANTS.REVIEWS_URL}delete/');

  /// Sends a review; [email] is optional, kept only to send the reviewer
  /// the station's reply. Left out when empty, so an update keeps the
  /// address given before.
  static Future<ReviewResult> submitReview({
    required int stationId,
    required int stars,
    required String message,
    required String userIdentifier,
    int? songId,
    String? email,
  }) async {
    try {
      final body = <String, Object>{
        'station_id': stationId,
        'message': message,
        'stars': stars,
        'user_identifier': userIdentifier,
      };
      if (songId != null && songId > 0) {
        body['song_id'] = songId;
      }
      final trimmedEmail = email?.trim() ?? '';
      if (trimmedEmail.isNotEmpty) {
        body['email'] = trimmedEmail;
      }
      final response = await http.post(
        _reviewsUrl,
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
        },
        body: jsonEncode(body),
      );

      final rejection = _emailRejection(response);
      if (rejection != null) return rejection;

      // The API's maintenance page refuses every POST (405): say so,
      // rather than call it a network error.
      if (ApiMaintenance.instance.observeResponse(response)) {
        return (
          success: false,
          error: maintenanceError,
          field: maintenanceField,
        );
      }

      if (response.statusCode != 200) {
        return (
          success: false,
          error: 'Eroare de rețea (${response.statusCode}). Încearcă din nou.',
          field: null,
        );
      }

      final result = jsonDecode(response.body) as Map<String, dynamic>;

      final submitData = result['data']?['submit_review'] as Map<String, dynamic>?;
      if (submitData == null) {
        return (
          success: false,
          error: _genericError,
          field: null,
        );
      }

      if (submitData['__typename'] == 'OperationInfo') {
        final messages = submitData['messages'] as List?;
        return (
          success: false,
          error: messages?.isNotEmpty == true
              ? messages![0]['message'] as String?
              : _genericError,
          field: null,
        );
      }

      // Nothing was saved (rate limit, a too long message…); the API words
      // these in English.
      if (submitData['success'] == false) {
        return (success: false, error: _genericError, field: null);
      }

      return (success: true, error: null, field: null);
    } catch (e) {
      developer.log("ReviewService: submitReview error: $e");
      return (
        success: false,
        error: _genericError,
        field: null,
      );
    }
  }

  /// The API's 400 for a bad email:
  /// `{"error": "<Romanian message>", "field": "email"}`.
  static ReviewResult? _emailRejection(http.Response response) {
    if (response.statusCode != 400) return null;
    try {
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (body is Map && body['field'] == 'email' && body['error'] is String) {
        return (success: false, error: body['error'] as String, field: 'email');
      }
    } on FormatException {
      // Not JSON: the general error applies.
    }
    return null;
  }

  static Future<({bool success, String? error})> deleteReview({
    required int stationId,
    int? songId,
  }) async {
    try {
      final body = <String, dynamic>{
        'station_id': stationId,
      };
      if (songId != null && songId > 0) {
        body['song_id'] = songId;
      }
      final response = await http.post(
        _deleteReviewUrl,
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
        },
        body: jsonEncode(body),
      );

      if (ApiMaintenance.instance.observeResponse(response)) {
        return (success: false, error: maintenanceError);
      }

      if (response.statusCode != 200) {
        return (
          success: false,
          error: 'Eroare de rețea (${response.statusCode}). Încearcă din nou.',
        );
      }

      final result = jsonDecode(response.body) as Map<String, dynamic>;
      final deleteData = result['data']?['delete_review'] as Map<String, dynamic>?;
      if (deleteData == null) {
        return (
          success: false,
          error: 'Nu am putut șterge recenzia. Încearcă din nou.',
        );
      }

      if (deleteData['__typename'] == 'OperationInfo') {
        final messages = deleteData['messages'] as List?;
        return (
          success: false,
          error: messages?.isNotEmpty == true
              ? messages![0]['message'] as String?
              : 'Nu am putut șterge recenzia. Încearcă din nou.',
        );
      }

      return (success: true, error: null);
    } catch (e) {
      developer.log("ReviewService: deleteReview error: $e");
      return (
        success: false,
        error: 'Nu am putut șterge recenzia. Încearcă din nou.',
      );
    }
  }
}
