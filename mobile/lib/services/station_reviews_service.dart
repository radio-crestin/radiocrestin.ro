import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:radio_crestin/constants.dart';
import 'package:radio_crestin/types/station_review.dart';
import 'package:radio_crestin/utils/api_utils.dart';

/// One page of a station's reviews, newest first; [hasMore] when the API
/// may have older ones.
typedef StationReviewsPage = ({List<StationReview> reviews, bool hasMore});

/// Reads a station's reviews, a page at a time, from `GET /api/v1/reviews`.
class StationReviewsService {
  StationReviewsService({http.Client? client}) : _client = client;

  final http.Client? _client;

  /// How many reviews a page asks for.
  static const pageSize = 20;

  static const _timeout = Duration(seconds: 15);

  /// The reviews of [stationId] after the first [offset]; throws when the
  /// API can't be reached or answers with an error.
  ///
  /// The timestamp rounds to 10 s, as the API's cache keys do. A backend
  /// that ignores `limit` sends every review at once: more than a page
  /// means there is nothing left to ask for.
  Future<StationReviewsPage> fetchPage({
    required int stationId,
    required int offset,
  }) async {
    final url = addTimestampToUrl(
      '${CONSTANTS.API_BASE_URL}/reviews'
      '?station_id=$stationId&limit=$pageSize&offset=$offset',
    );
    final headers = {'Accept': 'application/json'};
    final client = _client;
    final response = await (client == null
            ? http.get(Uri.parse(url), headers: headers)
            : client.get(Uri.parse(url), headers: headers))
        .timeout(_timeout);
    if (response.statusCode != 200) {
      throw HttpException('reviews: HTTP ${response.statusCode}');
    }
    // Decoded as UTF-8 whatever the headers say: Django's JSON names no
    // charset, which `http` would read as Latin-1.
    final body = jsonDecode(utf8.decode(response.bodyBytes));
    final data = body is Map ? body['data'] : null;
    final items = data is Map ? data['reviews'] : null;
    if (items is! List) {
      throw const FormatException('reviews: no data.reviews list');
    }
    return (
      reviews: items.map(StationReview.fromJson).nonNulls.toList(),
      hasMore: items.length == pageSize,
    );
  }
}
