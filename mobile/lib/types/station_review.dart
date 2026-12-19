import 'package:flutter/foundation.dart';

/// A listener's review of a station, as `GET /api/v1/reviews` lists it,
/// with the station's public reply when it has one.
@immutable
class StationReview {
  const StationReview({
    required this.id,
    required this.stars,
    required this.message,
    required this.createdAt,
    this.reply,
    this.replyAt,
  });

  final int id;
  final int stars;

  /// What the listener wrote; empty for a rating alone.
  final String message;
  final DateTime createdAt;

  /// The station's reply, plain text with its line breaks; null without
  /// one, or when staff hid it.
  final String? reply;

  /// When the reply was written or last edited.
  final DateTime? replyAt;

  /// The review in [json], or null when it lacks what a list needs.
  static StationReview? fromJson(Object? json) {
    if (json is! Map) return null;
    final id = json['id'];
    final stars = json['stars'];
    final createdAt = _time(json['created_at']);
    if (id is! int || stars is! num || createdAt == null) return null;
    final reply = (json['station_reply'] as String?)?.trim() ?? '';
    return StationReview(
      id: id,
      stars: stars.round().clamp(0, 5),
      message: (json['message'] as String?)?.trim() ?? '',
      createdAt: createdAt,
      reply: reply.isEmpty ? null : reply,
      replyAt: reply.isEmpty ? null : _time(json['station_reply_at']),
    );
  }

  static DateTime? _time(Object? value) =>
      value is String ? DateTime.tryParse(value)?.toLocal() : null;
}
