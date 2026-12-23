import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:extended_image/extended_image.dart';
import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import '../../appAudioHandler.dart';
import '../../constants.dart';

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

  /// The picture at [pixels] wide: Unsplash crops and sizes it; so does
  /// our CDN, where the backend copies it, up to [cdnMaxPixels], keeping
  /// the format and quality the backend asked for (`f`, `q`).
  String sized(int pixels) {
    final uri = Uri.tryParse(url);
    return switch (uri?.host) {
      'images.unsplash.com' => uri!.replace(queryParameters: {
          'w': '$pixels',
          'q': '75',
          'fm': 'jpg',
          'fit': 'crop',
        }).toString(),
      cdnHost => uri!.replace(queryParameters: {
          ...uri.queryParameters,
          'w': '${math.min(pixels, cdnMaxPixels)}',
        }).toString(),
      _ => url,
    };
  }

  /// Our CDN, which sizes a picture by its `w`.
  static const cdnHost = 'cdn.radiocrestin.ro';

  /// The widest picture the CDN makes.
  static const cdnMaxPixels = 3840;

  @override
  bool operator ==(Object other) => other is TvPicture && other.id == id;

  @override
  int get hashCode => id.hashCode;
}

/// Up to 50 pictures of the season, and where the walk goes on.
@immutable
class TvPictureBatch {
  const TvPictureBatch({
    required this.images,
    required this.nextBatch,
    this.seed,
  });

  factory TvPictureBatch.fromJson(Map<String, dynamic> json) => TvPictureBatch(
        images: [
          for (final item in (json['images'] as List? ?? const []))
            TvPicture.fromJson(item as Map<String, dynamic>),
        ],
        nextBatch: (json['next_batch'] as int?) ?? 0,
        seed: json['seed'] as String?,
      );

  final List<TvPicture> images;

  /// The batch to ask for once these have shown; 0 starts a new walk.
  final int nextBatch;

  /// The order of the walk, sent back with its next batches.
  final String? seed;
}

/// Which batch to ask for: no `seed` starts a walk in the order of the hour.
typedef TvBatchRequest = ({int number, String? seed});

/// The landscape pictures behind the player and the resting screens, from
/// the backend (`/api/v1/background-images/?season=current`), as Apple TV's
/// `BackgroundGallery`: the pictures of the season, 50 at a time; by day
/// mountains, fields, forests and sea, after dusk (or in the night hours)
/// stars, the moon and the aurora; shuffled, one at a time, another every
/// [TvAmbientSettings.pictureInterval]. While the song heard has categories
/// (moods), the pictures sharing one come up more often ([weightedPick]).
///
/// Once every picture of the hour in a batch has shown, the next batch
/// takes over; it is asked for as soon as a batch arrives, and its first
/// picture loaded, so the change shows no gap. The backend walks the
/// season's whole pool before a picture comes back.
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

  /// Wide enough for a 1080p screen; the screens and the preloading ask
  /// for the same size, so a preloaded picture is the one shown.
  static const screenPixels = 1920;

  static const _cacheKey = 'tv.backgroundPictures';

  static SharedPreferences get _prefs => GetIt.instance<SharedPreferences>();

  /// Every picture of the batch; [_order] holds those of the time of day,
  /// in the order they show.
  List<TvPicture> _all = const [];
  List<TvPicture> _order = const [];
  int _index = 0;
  bool _showsNight = false;
  bool _forcesNight = false;
  Timer? _rotation;
  final _random = math.Random();

  /// The pictures of this batch that have shown.
  final _shown = <int>{};

  /// Whether a batch came from the API since launch.
  bool _hasBatch = false;

  /// The batch after this one: its request, and the batch once it is here,
  /// with the picture of it that shows first, loaded ahead.
  TvBatchRequest _following = (number: 0, seed: null);
  TvPictureBatch? _upcoming;
  TvPicture? _upcomingFirst;
  bool _loadingUpcoming = false;

  /// Counts the batches taken: an answer for an earlier one is dropped.
  int _taken = 0;

  /// The moods of the song the listener hears: the current station's song,
  /// which follows the buffered audio, not the live one ahead of it.
  Set<String> Function() songCategories = _heardSongCategories;

  /// The picture on screen now, null before any arrived.
  TvPicture? current;

  /// Loads the first batch of the season, once; the saved one stays when
  /// the API does not answer, and the next call tries again.
  Future<void> refresh() async {
    if (_hasBatch) return;
    final batch = await _fetch((number: 0, seed: null));
    if (batch == null || batch.images.isEmpty || _hasBatch) return;
    _hasBatch = true;
    _take(batch);
  }

  /// A batch of the season's pictures; null when the API does not answer.
  static Future<TvPictureBatch?> _fetch(TvBatchRequest request) async {
    try {
      final response = await http
          .get(batchUri(request))
          .timeout(const Duration(seconds: 10));
      if (response.statusCode != 200) return null;
      return TvPictureBatch.fromJson(
          jsonDecode(response.body) as Map<String, dynamic>);
    } catch (e) {
      debugPrint('TvBackgroundGallery: batch ${request.number} failed: $e');
      return null;
    }
  }

  /// The address of a batch. A new walk carries the hour, which every
  /// cache keeps the answer for: a stale copy lives no longer.
  static Uri batchUri(TvBatchRequest request, {DateTime? at}) {
    final seed = request.seed;
    final seconds = (at ?? DateTime.now()).millisecondsSinceEpoch ~/ 1000;
    return Uri.parse('${CONSTANTS.API_BASE_URL}/background-images/')
        .replace(queryParameters: {
      'season': 'current',
      'batch': '${request.number}',
      if (seed != null)
        'seed': seed
      else
        'timestamp': '${seconds ~/ 3600 * 3600}',
    });
  }

  static List<TvPicture> _decode(String body) =>
      TvPictureBatch.fromJson(jsonDecode(body) as Map<String, dynamic>)
          .images;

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

  /// The next picture; after the last, the list in a new order, or the next
  /// batch once every picture of the hour has shown.
  void advance() {
    if (_showsNightNow != _showsNight) {
      _adopt(_all);
      return;
    }
    if (_order.isEmpty) return;
    final upcoming = _upcoming;
    if (_batchHasShown && upcoming != null) {
      _take(upcoming, first: _upcomingFirst);
      return;
    }
    if (_batchHasShown) _loadUpcoming();
    final picked = weightedPick(_order, songCategories(),
        after: current, random: _random);
    if (picked != null) {
      _show(picked);
      return;
    }
    _stepOrder();
    // A draw may have shown the order's next picture already.
    if (_order[_index] == current && _order.length > 1) _stepOrder();
    _show(_order[_index]);
  }

  /// Every picture of the hour in this batch has been on screen.
  bool get _batchHasShown => _order.every((p) => _shown.contains(p.id));

  void _show(TvPicture picture) {
    current = picture;
    _shown.add(picture.id);
    notifyListeners();
  }

  void _stepOrder() {
    _index++;
    if (_index >= _order.length) {
      _order = _reshuffled(_order, after: current);
      _index = 0;
    }
  }

  /// Shows [batch] from now on (from [first] when it has a picture of the
  /// hour), keeps it for the next launch and asks for the next.
  void _take(TvPictureBatch batch, {TvPicture? first}) {
    _taken++;
    _following = (
      number: batch.nextBatch,
      seed: batch.nextBatch == 0 ? null : batch.seed,
    );
    _upcoming = null;
    _upcomingFirst = null;
    _loadingUpcoming = false;
    _shown.clear();
    unawaited(
        _prefs.setString(_cacheKey, jsonEncode({'images': batch.images})));
    _adopt(batch.images, first: first);
    _loadUpcoming();
  }

  /// Asks for the batch after this one, unless it is here or on its way;
  /// its first picture of the hour starts loading at once.
  void _loadUpcoming() {
    if (!_hasBatch || _upcoming != null || _loadingUpcoming) return;
    _loadingUpcoming = true;
    final taken = _taken;
    unawaited(_fetch(_following).then((batch) {
      if (taken != _taken) return;
      _loadingUpcoming = false;
      if (batch == null || batch.images.isEmpty) return;
      final night = _showsNightNow;
      final first = ([...batch.images]..shuffle(_random)).firstWhere(
          (p) => p.showsAtNight(night),
          orElse: () => batch.images.first);
      _upcoming = batch;
      _upcomingFirst = first;
      unawaited(_preload(first));
    }));
  }

  /// Loads the picture into the image disk cache before it is on screen.
  static Future<void> _preload(TvPicture picture) async {
    try {
      await getNetworkImageData(picture.sized(screenPixels));
    } catch (e) {
      debugPrint('TvBackgroundGallery: preload failed: $e');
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

  /// Any picture of the batch but [other], whatever the hour (the verse's
  /// "Aleatorie").
  TvPicture? anyPicture({TvPicture? other}) {
    final others = _all.where((p) => p != other).toList();
    final from = others.isEmpty ? _all : others;
    return from.isEmpty ? null : from[math.Random().nextInt(from.length)];
  }

  void _adopt(List<TvPicture> list, {bool notify = true, TvPicture? first}) {
    _all = list;
    _showsNight = _showsNightNow;
    final ofTheHour = list.where((p) => p.showsAtNight(_showsNight)).toList();
    // A list without a picture for the hour shows what it has, and not the
    // picture on screen first.
    final order =
        _reshuffled(ofTheHour.isEmpty ? list : ofTheHour, after: current);
    final at = first == null || first == current ? -1 : order.indexOf(first);
    if (at > 0) {
      order[at] = order[0];
      order[0] = first!;
    }
    _order = order;
    _index = 0;
    current = _order.isEmpty ? null : _order.first;
    if (current case final shown?) _shown.add(shown.id);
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
