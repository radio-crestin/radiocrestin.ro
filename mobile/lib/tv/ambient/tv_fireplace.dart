import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:audio_service/audio_service.dart';
import 'package:crypto/crypto.dart';
import 'package:flutter/widgets.dart';
import 'package:get_it/get_it.dart';
import 'package:http/http.dart' as http;
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../appAudioHandler.dart';
import '../../constants.dart';

SharedPreferences get _prefs => GetIt.instance<SharedPreferences>();

/// How loud the fireplace's crackle plays under the radio: a share of the
/// radio's level. The crackle is mastered as loud as the stations (-16
/// LUFS), so "Încet" is about a tenth of what the radio sounds. Apple TV's
/// `FireplaceSoundLevel`.
enum TvFireplaceSoundLevel {
  off('Oprit', 'Doar imaginea focului, fără sunet.', 0),
  quiet('Încet', 'Un trosnet abia auzit sub radio.', 0.12),
  medium('Mediu', 'Focul se aude clar, radioul rămâne în față.', 0.25),
  loud('Tare', 'Focul se aude aproape cât radioul.', 0.45);

  const TvFireplaceSoundLevel(this.label, this.explanation, this.share);

  final String label;
  final String explanation;

  /// The crackle's volume as a share of the radio's.
  final double share;
}

/// The fireplace's settings, kept across launches, as Apple TV's
/// `FireplaceSettings`: Settings' "Șemineu" (off by default) shows a
/// two-state button in the top right corners, which lights the fire or
/// puts it out; turning it on in Settings lights it at once.
class TvFireplaceSettings extends ChangeNotifier {
  TvFireplaceSettings._() {
    _load();
  }

  static final instance = TvFireplaceSettings._();

  static const availableKey = 'tv.fireplace';
  static const onKey = 'tv.fireplaceOn';
  static const soundKey = 'tv.fireplaceSound';
  static const keys = [availableKey, onKey, soundKey];

  /// Settings' "Șemineu": the corner button shows.
  late bool isAvailable;

  /// The corner button: the fire burns.
  late bool isOn;

  /// Settings' "Sunet șemineu".
  late TvFireplaceSoundLevel soundLevel;

  /// The fire shows (and, with the radio playing, crackles).
  bool get burns => isAvailable && isOn;

  void _load() {
    isAvailable = _prefs.getBool(availableKey) ?? false;
    isOn = _prefs.getBool(onKey) ?? true;
    soundLevel = TvFireplaceSoundLevel.values.firstWhere(
      (level) => level.name == _prefs.getString(soundKey),
      orElse: () => TvFireplaceSoundLevel.quiet,
    );
  }

  /// Settings' "Șemineu": on, the fire is lit at once.
  void setAvailable(bool available) {
    isAvailable = available;
    if (available) isOn = true;
    unawaited(_prefs.setBool(availableKey, available));
    unawaited(_prefs.setBool(onKey, isOn));
    notifyListeners();
  }

  /// The corner button.
  void toggle() {
    isOn = !isOn;
    unawaited(_prefs.setBool(onKey, isOn));
    notifyListeners();
  }

  void setSoundLevel(TvFireplaceSoundLevel level) {
    soundLevel = level;
    unawaited(_prefs.setString(soundKey, level.name));
    notifyListeners();
  }

  /// Back to the defaults, after [TvSettingsDefaults.reset].
  void reload() {
    _load();
    notifyListeners();
  }
}

/// One of the backend's looping videos (`/api/v1/background-videos/`).
@immutable
class TvBackgroundVideo {
  const TvBackgroundVideo({
    required this.slug,
    required this.kind,
    required this.videoUrl,
    this.soundUrl,
    this.author = '',
    this.sourceUrl,
  });

  factory TvBackgroundVideo.fromJson(Map<String, dynamic> json) {
    String? url(String key) {
      final value = json[key] as String?;
      return value == null || value.isEmpty ? null : value;
    }

    return TvBackgroundVideo(
      slug: json['slug'] as String? ?? '',
      kind: json['kind'] as String? ?? '',
      videoUrl: json['video_url'] as String? ?? '',
      soundUrl: url('sound_url'),
      author: json['author'] as String? ?? '',
      sourceUrl: url('source_url'),
    );
  }

  final String slug;

  /// "fireplace", "rain", "snow", …
  final String kind;
  final String videoUrl;
  final String? soundUrl;
  final String author;
  final String? sourceUrl;

  /// Where it was found, for its credit: "Pexels", "Pixabay".
  String? get sourceName {
    final host = Uri.tryParse(sourceUrl ?? '')?.host.toLowerCase() ?? '';
    for (final name in const ['Pexels', 'Pixabay', 'Mixkit']) {
      if (host.contains(name.toLowerCase())) return name;
    }
    return null;
  }

  /// The list's first fireplace: the editor's order.
  static TvBackgroundVideo? firstFireplace(List<TvBackgroundVideo> videos) =>
      videos
          .where((v) => v.kind == 'fireplace' && v.videoUrl.isNotEmpty)
          .firstOrNull;
}

/// What the crackle depends on, at a moment (Apple TV's
/// `FireplaceSoundInputs`).
@immutable
class TvFireplaceSoundInputs {
  const TvFireplaceSoundInputs({
    this.fireBurns = false,
    this.level = TvFireplaceSoundLevel.quiet,
    this.radioIsHeard = false,
    this.isAppActive = true,
    this.hasSound = false,
  });

  /// The fire shows: lit in the corner, the station not a video.
  final bool fireBurns;
  final TvFireplaceSoundLevel level;

  /// The radio is heard now: it plays and is not connecting or buffering.
  final bool radioIsHeard;

  /// The app is in front: out of it, the radio goes on alone.
  final bool isAppActive;

  /// The fire's sound is on this TV (downloaded).
  final bool hasSound;

  /// The crackle's volume now, 0 to 1; 0 keeps it silent and paused.
  double get volume =>
      fireBurns && isAppActive && radioIsHeard && hasSound ? level.share : 0;

  TvFireplaceSoundInputs copyWith({
    bool? fireBurns,
    TvFireplaceSoundLevel? level,
    bool? radioIsHeard,
    bool? isAppActive,
    bool? hasSound,
  }) =>
      TvFireplaceSoundInputs(
        fireBurns: fireBurns ?? this.fireBurns,
        level: level ?? this.level,
        radioIsHeard: radioIsHeard ?? this.radioIsHeard,
        isAppActive: isAppActive ?? this.isAppActive,
        hasSound: hasSound ?? this.hasSound,
      );

  @override
  bool operator ==(Object other) =>
      other is TvFireplaceSoundInputs &&
      other.fireBurns == fireBurns &&
      other.level == level &&
      other.radioIsHeard == radioIsHeard &&
      other.isAppActive == isAppActive &&
      other.hasSound == hasSound;

  @override
  int get hashCode =>
      Object.hash(fireBurns, level, radioIsHeard, isAppActive, hasSound);
}

/// The fireplace, as Apple TV's `Fireplace`: a fire's video looping,
/// muted, behind the list, the station page and the resting screen in
/// place of the pictures, and its crackle softly under the radio.
///
/// The crackle plays only while the radio is heard, fading in and out with
/// it in half a second (a pause, a stall while it buffers, a station that
/// connects), and stops at once when the app leaves the screen. A station
/// that is a video puts the fire out while it plays. Both play on
/// media_kit players of their own, which take no audio focus: the radio is
/// never ducked.
///
/// The files are downloaded once, into the cache, when the listener turns
/// the fireplace on, and loop from there.
class TvFireplace extends ChangeNotifier {
  TvFireplace._();

  static final instance = TvFireplace._();

  static const _cacheKey = 'tv.backgroundVideos';
  static const _fadeDuration = Duration(milliseconds: 500);
  static const _fadeSteps = 10;

  final settings = TvFireplaceSettings.instance;
  final List<StreamSubscription<Object?>> _subscriptions = [];
  AppLifecycleListener? _lifecycle;
  bool _started = false;

  /// The fireplace shown, null until a list with one loads.
  TvBackgroundVideo? video;
  String? _videoFile;
  String? _soundFile;
  Future<void>? _preparing;

  Player? _videoPlayer;

  /// The fire's video, once its file is here and opened.
  VideoController? videoController;
  Player? _soundPlayer;

  bool _radioIsVideo = false;
  TvFireplaceSoundInputs _inputs = const TvFireplaceSoundInputs();
  double _soundVolume = 0;
  bool _soundPlays = false;
  Timer? _fade;

  /// The fire shows now: lit, its video ready, the station not a video.
  bool get isShowing => _fireBurns && videoController != null;

  bool get _fireBurns => settings.burns && !_radioIsVideo;

  /// The crackle plays now (for the e2e tests).
  bool get soundIsPlaying => _soundPlayer?.state.playing ?? false;

  /// The crackle's volume now, 0 to 1 (for the e2e tests).
  double get soundVolume => _soundVolume;

  /// What the crackle follows now.
  TvFireplaceSoundInputs get soundInputs => _inputs;

  /// Starts following the settings, the radio and the app; Android TV only.
  void start() {
    if (_started) return;
    _started = true;
    final saved = _prefs.getString(_cacheKey);
    if (saved != null) video = _firstFireplace(saved);
    settings.addListener(_onSettings);
    final audio = GetIt.instance<AppAudioHandler>();
    _subscriptions
      ..add(audio.playbackState.stream.listen(_onPlayback))
      ..add(audio.isVideoMode.stream.listen((isVideo) {
        _radioIsVideo = isVideo;
        _update();
      }));
    _lifecycle = AppLifecycleListener(onStateChange: _onLifecycle);
    _inputs = _inputs.copyWith(level: settings.soundLevel);
    unawaited(refresh());
  }

  /// Loads the list of videos, then the fire's files once the listener
  /// turned the fireplace on: nobody else downloads them.
  Future<void> refresh() async {
    final hour = DateTime.now().millisecondsSinceEpoch ~/ 1000 ~/ 3600 * 3600;
    try {
      final response = await http
          .get(Uri.parse(
              '${CONSTANTS.API_BASE_URL}/background-videos/?timestamp=$hour'))
          .timeout(const Duration(seconds: 10));
      if (response.statusCode == 200) {
        unawaited(_prefs.setString(_cacheKey, response.body));
        final first = _firstFireplace(response.body);
        if (first?.videoUrl != video?.videoUrl ||
            first?.soundUrl != video?.soundUrl) {
          video = first;
          _videoFile = null;
          _soundFile = null;
          await _closePlayers();
        }
      }
    } catch (e) {
      debugPrint('TvFireplace: refresh failed: $e');
    }
    if (settings.isAvailable) await _prepare();
  }

  static TvBackgroundVideo? _firstFireplace(String body) {
    try {
      final json = jsonDecode(body) as Map<String, dynamic>;
      return TvBackgroundVideo.firstFireplace([
        for (final item in (json['videos'] as List? ?? const []))
          TvBackgroundVideo.fromJson(item as Map<String, dynamic>),
      ]);
    } catch (e) {
      debugPrint('TvFireplace: bad list: $e');
      return null;
    }
  }

  void _onSettings() {
    _inputs = _inputs.copyWith(level: settings.soundLevel);
    if (settings.isAvailable) unawaited(_prepare());
    _update();
  }

  void _onPlayback(PlaybackState state) {
    final heard = state.playing &&
        state.processingState == AudioProcessingState.ready;
    if (heard == _inputs.radioIsHeard) return;
    _inputs = _inputs.copyWith(radioIsHeard: heard);
    _applySound();
  }

  void _onLifecycle(AppLifecycleState state) {
    final active = switch (state) {
      AppLifecycleState.paused || AppLifecycleState.hidden => false,
      AppLifecycleState.resumed => true,
      _ => _inputs.isAppActive,
    };
    if (active == _inputs.isAppActive) return;
    _inputs = _inputs.copyWith(isAppActive: active);
    _update();
  }

  // MARK: - Files

  /// Downloads the fire's video and sound unless they are here already,
  /// then opens them. One download at a time.
  Future<void> _prepare() => _preparing ??= _downloadAndOpen().whenComplete(
        () => _preparing = null,
      );

  Future<void> _downloadAndOpen() async {
    final fire = video;
    if (fire == null) return;
    final folder = Directory('${(await getApplicationCacheDirectory()).path}'
        '/background_videos');
    await folder.create(recursive: true);
    _videoFile ??= await _store(fire.videoUrl, folder);
    final sound = fire.soundUrl;
    if (sound != null) _soundFile ??= await _store(sound, folder);
    await _removeOtherFiles(folder);
    await _openPlayers();
  }

  /// The file [url] is kept in, downloaded unless it is there: named
  /// after the URL, so a new file at another address is downloaded again.
  Future<String?> _store(String url, Directory folder) async {
    final uri = Uri.parse(url);
    final name = '${md5.convert(utf8.encode(url))}-${uri.pathSegments.last}';
    final file = File('${folder.path}/$name');
    if (await file.exists() && await file.length() > 0) return file.path;
    final partial = File('${file.path}.part');
    final client = http.Client();
    try {
      final response = await client
          .send(http.Request('GET', uri))
          .timeout(const Duration(seconds: 20));
      if (response.statusCode != 200) return null;
      final sink = partial.openWrite();
      await response.stream.pipe(sink);
      await partial.rename(file.path);
      return file.path;
    } catch (e) {
      debugPrint('TvFireplace: download of $url failed: $e');
      if (await partial.exists()) await partial.delete();
      return null;
    } finally {
      client.close();
    }
  }

  Future<void> _removeOtherFiles(Directory folder) async {
    final kept = {_videoFile, _soundFile};
    await for (final entry in folder.list()) {
      if (entry is File && !kept.contains(entry.path)) {
        await entry.delete();
      }
    }
  }

  // MARK: - Players

  Future<void> _openPlayers() async {
    MediaKit.ensureInitialized();
    final videoFile = _videoFile;
    if (videoFile != null && _videoPlayer == null) {
      final player = Player(
        configuration: const PlayerConfiguration(title: 'Radio Crestin'),
      );
      await player.setVolume(0);
      await player.setPlaylistMode(PlaylistMode.single);
      final controller = VideoController(player);
      await player.open(Media(Uri.file(videoFile).toString()), play: false);
      _videoPlayer = player;
      videoController = controller;
    }
    final soundFile = _soundFile;
    if (soundFile != null && _soundPlayer == null) {
      final player = Player(
        configuration: const PlayerConfiguration(title: 'Radio Crestin'),
      );
      await player.setVolume(0);
      await player.setPlaylistMode(PlaylistMode.single);
      await player.open(Media(Uri.file(soundFile).toString()), play: false);
      _soundPlayer = player;
    }
    _inputs = _inputs.copyWith(hasSound: _soundPlayer != null);
    _update();
  }

  /// Another fireplace replaced this one: its players go with its files.
  Future<void> _closePlayers() async {
    _fade?.cancel();
    final players = [_videoPlayer, _soundPlayer];
    _videoPlayer = null;
    _soundPlayer = null;
    videoController = null;
    _soundPlays = false;
    _soundVolume = 0;
    _inputs = _inputs.copyWith(hasSound: false);
    notifyListeners();
    for (final player in players) {
      await player?.dispose();
    }
  }

  void _update() {
    final fireBurns = _fireBurns;
    final player = _videoPlayer;
    if (player != null) {
      final shows = isShowing && _inputs.isAppActive;
      if (shows != player.state.playing) {
        unawaited(shows ? player.play() : player.pause());
      }
    }
    _inputs = _inputs.copyWith(fireBurns: fireBurns);
    _applySound();
    notifyListeners();
  }

  // MARK: - The crackle

  void _applySound() {
    final player = _soundPlayer;
    if (player == null) return;
    final target = _inputs.volume;
    if (!_inputs.isAppActive) {
      _fade?.cancel();
      _setSoundVolume(0);
      _soundPlays = false;
      unawaited(player.pause());
      return;
    }
    _fadeTo(target, player);
  }

  void _fadeTo(double target, Player player) {
    _fade?.cancel();
    if (target > 0 && !_soundPlays) {
      _soundPlays = true;
      _setSoundVolume(0);
      unawaited(player.play());
    }
    if (target == _soundVolume) {
      _finishFade(target, player);
      return;
    }
    final start = _soundVolume;
    var step = 0;
    _fade = Timer.periodic(
        _fadeDuration ~/ _fadeSteps, (timer) {
      step++;
      _setSoundVolume(fadeVolume(start, target, step / _fadeSteps));
      if (step >= _fadeSteps) {
        timer.cancel();
        _finishFade(target, player);
      }
    });
  }

  void _finishFade(double target, Player player) {
    _setSoundVolume(target);
    if (target == 0 && _soundPlays) {
      _soundPlays = false;
      unawaited(player.pause());
    }
  }

  void _setSoundVolume(double volume) {
    _soundVolume = volume;
    unawaited(_soundPlayer?.setVolume(volume * 100));
  }

  /// The volume [progress] (0 to 1) of the way from [start] to [target],
  /// on an equal-power curve: a linear fade sounded as if it dropped at
  /// its start.
  static double fadeVolume(double start, double target, double progress) {
    final curve = math.sin(progress.clamp(0, 1) * math.pi / 2);
    return start + (target - start) * curve;
  }

  @override
  void dispose() {
    for (final subscription in _subscriptions) {
      subscription.cancel();
    }
    _lifecycle?.dispose();
    _fade?.cancel();
    settings.removeListener(_onSettings);
    unawaited(_videoPlayer?.dispose());
    unawaited(_soundPlayer?.dispose());
    super.dispose();
  }
}
