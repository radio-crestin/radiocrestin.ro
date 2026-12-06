import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import '../../appAudioHandler.dart';

/// One of Radio Creștin's landscape pictures.
@immutable
class TvPicture {
  const TvPicture({
    required this.id,
    required this.url,
    required this.photographer,
    this.timeOfDay,
    this.categories = const [],
  });

  factory TvPicture.fromJson(Map<String, dynamic> json) => TvPicture(
        id: json['id'] as int,
        url: json['url'] as String,
        photographer: (json['photographer'] as String?) ?? '',
        timeOfDay: json['time_of_day'] as String?,
        categories: (json['categories'] as List?)?.whereType<String>().toList()
            ?? const [],
      );

  final int id;
  final String url;
  final String photographer;

  /// "day", "night", or null for any hour.
  final String? timeOfDay;

  /// The moods it suits ("craciun", "linistit"); empty from an API
  /// before them.
  final List<String> categories;

  Map<String, dynamic> toJson() => {
        'id': id,
        'url': url,
        'photographer': photographer,
        'time_of_day': timeOfDay,
        'categories': categories,
      };

  bool showsAtNight(bool night) => switch (timeOfDay) {
        'night' => night,
        'day' => !night,
        _ => true,
      };

  /// The picture at [pixels] wide: Unsplash crops and sizes it.
  String sized(int pixels) {
    final uri = Uri.tryParse(url);
    if (uri == null || uri.host != 'images.unsplash.com') return url;
    return uri.replace(queryParameters: {
      'w': '$pixels',
      'q': '75',
      'fm': 'jpg',
      'fit': 'crop',
    }).toString();
  }

  @override
  bool operator ==(Object other) => other is TvPicture && other.id == id;

  @override
  int get hashCode => id.hashCode;
}

/// The landscape pictures behind the player and the resting screens, from
/// the backend (`/api/v1/background-images/`), as Apple TV's
/// `BackgroundGallery`: by day mountains, fields, forests and sea, after
/// dusk (or in the night hours) stars, the moon and the aurora; shuffled,
/// one at a time, another every [TvAmbientSettings.pictureInterval].
/// While the song heard has categories (moods), the pictures sharing one
/// come up more often ([weightedPick]).
class TvBackgroundGallery extends ChangeNotifier {
  TvBackgroundGallery._() {
    final saved = _prefs.getString(_cacheKey);
    if (saved != null) {
      try {
        _adopt(_decode(saved), notify: false);
      } catch (e) {
        debugPrint('TvBackgroundGallery: bad cache: $e');
      }
    }
  }

  static final instance = TvBackgroundGallery._();

  static const _cacheKey = 'tv.backgroundPictures';
  static const _api = 'https://api.radiocrestin.ro/api/v1/background-images/';

  static SharedPreferences get _prefs => GetIt.instance<SharedPreferences>();

  List<TvPicture> _all = const [];
  List<TvPicture> _order = const [];
  int _index = 0;
  bool _showsNight = false;
  bool _forcesNight = false;
  Timer? _rotation;
  final _random = math.Random();

  /// The moods of the song the listener hears: the current station's song,
  /// which follows the buffered audio, not the live one ahead of it.
  Set<String> Function() songCategories = _heardSongCategories;

  /// The picture on screen now, null before any arrived.
  TvPicture? current;

  /// Loads the pictures, at most once a day from the backend's cache.
  Future<void> refresh() async {
    final day = DateTime.now().millisecondsSinceEpoch ~/ 1000 ~/ 86400 * 86400;
    try {
      final response = await http
          .get(Uri.parse('$_api?timestamp=$day'))
          .timeout(const Duration(seconds: 10));
      if (response.statusCode != 200) return;
      final fresh = _decode(response.body);
      if (fresh.isEmpty) return;
      unawaited(_prefs.setString(_cacheKey, response.body));
      // Pictures equal by id: compare what they carry, categories included.
      if (jsonEncode(fresh) == jsonEncode(_all)) return;
      _adopt(fresh);
    } catch (e) {
      debugPrint('TvBackgroundGallery: refresh failed: $e');
    }
  }

  static List<TvPicture> _decode(String body) {
    final json = jsonDecode(body) as Map<String, dynamic>;
    return [
      for (final item in (json['images'] as List? ?? const []))
        TvPicture.fromJson(item as Map<String, dynamic>),
    ];
  }

  /// Shows another picture every [interval].
  void rotate(Duration interval) {
    _rotation?.cancel();
    _rotation = Timer.periodic(interval, (_) => advance());
  }

  /// Shows only the night's pictures, in the night hours.
  void forceNight(bool on) {
    if (on == _forcesNight) return;
    _forcesNight = on;
    if (_all.isNotEmpty) _adopt(_all);
  }

  bool get _showsNightNow => _forcesNight || TvSolarClock.isDarkNow();

  void advance() {
    if (_showsNightNow != _showsNight) {
      _adopt(_all);
      return;
    }
    if (_order.isEmpty) return;
    final picked = weightedPick(_order, songCategories(),
        after: current, random: _random);
    if (picked != null) {
      current = picked;
      notifyListeners();
      return;
    }
    _stepOrder();
    // A draw may have shown the order's next picture already.
    if (_order[_index] == current && _order.length > 1) _stepOrder();
    current = _order[_index];
    notifyListeners();
  }

  void _stepOrder() {
    _index++;
    if (_index >= _order.length) {
      _order = _reshuffled(_order, after: current);
      _index = 0;
    }
  }

  /// How much a category shared with the song heard adds to a picture's
  /// weight of 1: one shared makes it 5 times as likely as a picture
  /// sharing none, which still keeps its chance.
  static const weightPerSharedCategory = 4;

  static int weightOf(TvPicture picture, Set<String> songCategories) =>
      1 +
      weightPerSharedCategory *
          picture.categories.toSet().intersection(songCategories).length;

  /// The next picture for a song of [songCategories]: any of [pictures]
  /// but [after], in proportion to its [weightOf]. Null when the song has
  /// no categories or no picture shares one: the shuffled order goes on.
  static TvPicture? weightedPick(
    List<TvPicture> pictures,
    Set<String> songCategories, {
    TvPicture? after,
    required math.Random random,
  }) {
    if (songCategories.isEmpty) return null;
    final others = pictures.where((p) => p != after).toList();
    final candidates = others.isEmpty ? pictures : others;
    final weights = [for (final p in candidates) weightOf(p, songCategories)];
    if (!weights.any((w) => w > 1)) return null;
    var remaining = random.nextInt(weights.reduce((a, b) => a + b));
    for (var i = 0; i < candidates.length; i++) {
      if (remaining < weights[i]) return candidates[i];
      remaining -= weights[i];
    }
    return candidates.last;
  }

  static Set<String> _heardSongCategories() {
    final getIt = GetIt.instance;
    if (!getIt.isRegistered<AppAudioHandler>()) return const {};
    final station = getIt<AppAudioHandler>().currentStation.valueOrNull;
    return station?.songCategories.toSet() ?? const {};
  }

  /// Any picture but [other], whatever the hour (the verse's "Aleatorie").
  TvPicture? anyPicture({TvPicture? other}) {
    final others = _all.where((p) => p != other).toList();
    final from = others.isEmpty ? _all : others;
    return from.isEmpty ? null : from[math.Random().nextInt(from.length)];
  }

  void _adopt(List<TvPicture> list, {bool notify = true}) {
    _all = list;
    _showsNight = _showsNightNow;
    final ofTheHour = list.where((p) => p.showsAtNight(_showsNight)).toList();
    _order = [...(ofTheHour.isEmpty ? list : ofTheHour)]..shuffle();
    _index = 0;
    current = _order.isEmpty ? null : _order.first;
    if (notify) notifyListeners();
  }

  static List<TvPicture> _reshuffled(List<TvPicture> pictures,
      {TvPicture? after}) {
    final order = [...pictures]..shuffle();
    if (order.length > 1 && order.first == after) {
      final first = order[0];
      order[0] = order[1];
      order[1] = first;
    }
    return order;
  }

  @override
  void dispose() {
    _rotation?.cancel();
    super.dispose();
  }
}

/// Whether the sun is down, from the time and the place the time zone
/// gives (Romania for Romania and Moldova), as Apple TV's `SolarClock`.
abstract final class TvSolarClock {
  static bool isDarkNow() => elevation(DateTime.now()) < -6;

  /// The sun's height over the horizon, in degrees.
  static double elevation(DateTime date) {
    final offset = date.timeZoneOffset.inMinutes / 60;
    final romanian = offset == 2 || offset == 3;
    final latitude = romanian ? 45.9 : 45.0;
    final dst = romanian && offset == 3 ? 1 : 0;
    final longitude = romanian ? 24.9 : (offset - dst) * 15;
    final days = date.toUtc().millisecondsSinceEpoch / 86400000 +
        2440587.5 -
        2451545;
    final meanLongitude = 280.460 + 0.9856474 * days;
    final meanAnomaly = _radians(357.528 + 0.9856003 * days);
    final ecliptic = _radians(meanLongitude +
        1.915 * math.sin(meanAnomaly) +
        0.020 * math.sin(2 * meanAnomaly));
    final obliquity = _radians(23.439 - 0.0000004 * days);
    final declination = math.asin(math.sin(obliquity) * math.sin(ecliptic));
    final rightAscension = math.atan2(
        math.cos(obliquity) * math.sin(ecliptic), math.cos(ecliptic));
    final sidereal = (280.46061837 + 360.98564736629 * days) % 360;
    final hourAngle = _radians(sidereal + longitude) - rightAscension;
    final lat = _radians(latitude);
    final height = math.asin(math.sin(lat) * math.sin(declination) +
        math.cos(lat) * math.cos(declination) * math.cos(hourAngle));
    return height * 180 / math.pi;
  }

  static double _radians(double degrees) => degrees * math.pi / 180;
}
