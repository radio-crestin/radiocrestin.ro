import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

/// The day's verse: the same for everyone that day, from
/// versete-biblice.ro through the backend.
@immutable
class TvVerse {
  const TvVerse({
    required this.reference,
    required this.text,
    required this.translation,
    this.imageUrl,
  });

  factory TvVerse.fromJson(Map<String, dynamic> json) => TvVerse(
        reference: json['reference'] as String,
        text: json['text'] as String,
        translation: (json['translation'] as String?) ?? '',
        imageUrl: json['image_url'] as String?,
      );

  final String reference;
  final String text;
  final String translation;
  final String? imageUrl;

  Map<String, dynamic> toJson() => {
        'reference': reference,
        'text': text,
        'translation': translation,
        'image_url': imageUrl,
      };
}

/// Keeps the verse of the day (`/api/v1/daily-verse/`), cached until the
/// answer's `valid_until` (midnight in Romania), as Apple TV's
/// `DailyVerseStore`. A failed load tries again 15 minutes later.
class TvDailyVerse extends ChangeNotifier {
  TvDailyVerse._() {
    final saved = _prefs.getString(_savedKey);
    if (saved == null) return;
    try {
      final json = jsonDecode(saved) as Map<String, dynamic>;
      final until = DateTime.parse(json['valid_until'] as String);
      if (until.isAfter(DateTime.now())) {
        verse = TvVerse.fromJson(json['verse'] as Map<String, dynamic>);
        _validUntil = until;
      }
    } catch (e) {
      debugPrint('TvDailyVerse: bad cache: $e');
    }
  }

  static final instance = TvDailyVerse._();

  static const _savedKey = 'tv.dailyVerse';
  static const _api = 'https://api.radiocrestin.ro/api/v1/daily-verse/';
  static const _retryAfter = Duration(minutes: 15);

  static SharedPreferences get _prefs => GetIt.instance<SharedPreferences>();

  TvVerse? verse;
  DateTime? _validUntil;
  Timer? _renewal;

  /// Loads the verse now if it is out of date, and again when it expires.
  void keepCurrent() {
    _renewal?.cancel();
    final until = _validUntil;
    if (until != null && until.isAfter(DateTime.now())) {
      _renewal = Timer(
          until.difference(DateTime.now()) + const Duration(seconds: 5),
          keepCurrent);
      return;
    }
    _refresh().then((ok) {
      _renewal?.cancel();
      _renewal = Timer(ok ? Duration.zero : _retryAfter, keepCurrent);
    });
  }

  Future<bool> _refresh() async {
    try {
      final day = _romanianDayStart(DateTime.now());
      final response = await http
          .get(Uri.parse('$_api?timestamp=${day.millisecondsSinceEpoch ~/ 1000}'))
          .timeout(const Duration(seconds: 10));
      if (response.statusCode != 200) return false;
      final json = jsonDecode(response.body) as Map<String, dynamic>;
      final until = DateTime.tryParse(json['valid_until'] as String? ?? '') ??
          day.add(const Duration(days: 1));
      final fresh = json['verse'] as Map<String, dynamic>?;
      verse = fresh == null ? null : TvVerse.fromJson(fresh);
      _validUntil = until;
      if (fresh == null) {
        await _prefs.remove(_savedKey);
      } else {
        await _prefs.setString(_savedKey,
            jsonEncode({'verse': fresh, 'valid_until': until.toIso8601String()}));
      }
      notifyListeners();
      return true;
    } catch (e) {
      debugPrint('TvDailyVerse: refresh failed: $e');
      return false;
    }
  }

  /// Midnight in Romania (UTC+2, +3 in summer) at or before [now]: the
  /// day the backend keys its verse by.
  static DateTime _romanianDayStart(DateTime now) {
    final utc = now.toUtc();
    final offset = _romanianOffset(utc);
    final local = utc.add(offset);
    return DateTime.utc(local.year, local.month, local.day).subtract(offset);
  }

  /// Romania's offset from UTC: +3 from the last Sunday of March to the
  /// last Sunday of October (at 01:00 UTC), +2 otherwise.
  static Duration _romanianOffset(DateTime utc) {
    DateTime lastSunday(int month) {
      final last = DateTime.utc(utc.year, month + 1, 0, 1);
      return last.subtract(Duration(days: last.weekday % 7));
    }

    final summer =
        !utc.isBefore(lastSunday(3)) && utc.isBefore(lastSunday(10));
    return Duration(hours: summer ? 3 : 2);
  }

  @override
  void dispose() {
    _renewal?.cancel();
    super.dispose();
  }
}
