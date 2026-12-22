import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/foundation.dart' show listEquals;
import 'package:flutter/widgets.dart';
import 'package:get_it/get_it.dart';
import 'package:http/http.dart' as http;
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../appAudioHandler.dart';
import '../../constants.dart';
import '../../services/default_settings.dart';
import 'tv_fireplace_video.dart';
import 'tv_media_file_cache.dart';
import 'tv_video_quality.dart';

SharedPreferences get _prefs => GetIt.instance<SharedPreferences>();

/// How loud the fireplace's crackle plays under the radio: a share of the
/// radio's level. The crackle is mastered as loud as the stations (-16
/// LUFS), so "Încet" plays about 12 dB under the radio: heard across a
/// room without clouding the music. At a tenth (-18 dB) the user did not
/// hear it at all. Apple TV's `FireplaceSoundLevel`.
enum TvFireplaceSoundLevel {
  off('Oprit', 'Doar imaginea focului, fără sunet.', 0),
  quiet('Încet', 'Trosnetul focului, încet, sub radio.', 0.25),
  medium('Mediu', 'Focul se aude clar, radioul rămâne în față.', 0.4),
  loud('Tare', 'Focul se aude aproape cât radioul.', 0.6);

  const TvFireplaceSoundLevel(this.label, this.explanation, this.share);

  final String label;
  final String explanation;

  /// The crackle's volume as a share of the radio's.
  final double share;
}

/// The fireplace's settings, kept across launches, as Apple TV's
/// `FireplaceSettings`: a row of the menu under Settings, in the top right
/// corners, lights the fire or puts it out ("Pornește șemineul", "Oprește
/// șemineul"), shown from the first launch with the fire out until it is
/// pressed; Settings' "Șemineu în meniu" hides it, and the fire with it.
class TvFireplaceSettings extends ChangeNotifier {
  TvFireplaceSettings._() {
    _load();
    Listenable.merge(flagDefaults).addListener(reload);
  }

  static final instance = TvFireplaceSettings._();

  // Each setting's default until the listener picks: its PostHog flag's,
  // else the app's own. Apple TV reads the same flags.

  /// "Șemineu în meniu": shown.
  static final shownDefault = FlagDefault(
    flagKey: 'default-fireplace-shown',
    builtInDefault: true,
    fromVariant: FlagVariants.onOff,
  );

  /// "Sunet șemineu": "Încet".
  static final soundDefault = FlagDefault(
    flagKey: 'default-fireplace-sound',
    builtInDefault: TvFireplaceSoundLevel.quiet,
    fromVariant: FlagVariants.named(TvFireplaceSoundLevel.values),
  );

  static final List<FlagDefault> flagDefaults = [shownDefault, soundDefault];

  static const availableKey = 'tv.fireplace';
  static const onKey = 'tv.fireplaceOn';
  static const soundKey = 'tv.fireplaceSound';
  static const keys = [availableKey, onKey, soundKey];

  /// Settings' "Șemineu în meniu": the menu's row shows.
  late bool isAvailable;

  /// The menu's row: the fire burns. Out until it is pressed.
  late bool isOn;

  /// Settings' "Sunet șemineu".
  late TvFireplaceSoundLevel soundLevel;

  /// The fire shows and, in the app, crackles.
  bool get burns => isAvailable && isOn;

  void _load() {
    isAvailable = _prefs.getBool(availableKey) ?? shownDefault.value;
    isOn = _prefs.getBool(onKey) ?? false;
    soundLevel = TvFireplaceSoundLevel.values.firstWhere(
      (level) => level.name == _prefs.getString(soundKey),
      orElse: () => soundDefault.value,
    );
  }

  /// Settings' "Șemineu în meniu": shown or hidden. The fire stays as the
  /// row left it.
  void setAvailable(bool available) {
    isAvailable = available;
    unawaited(_prefs.setBool(availableKey, available));
    notifyListeners();
  }

  /// The menu's row.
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

  /// Back to the defaults, after [TvSettingsDefaults.reset], or to new
  /// ones where the listener chose nothing.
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
    this.hlsUrl,
    this.qualities = const [],
    this.soundUrl,
    this.author = '',
    this.sourceUrl,
  });

  /// A list saved by an older version has no `hls_url` nor `qualities`.
  factory TvBackgroundVideo.fromJson(Map<String, dynamic> json) {
    String? url(String key) {
      final value = json[key] as String?;
      return value == null || value.isEmpty ? null : value;
    }

    return TvBackgroundVideo(
      slug: json['slug'] as String? ?? '',
      kind: json['kind'] as String? ?? '',
      videoUrl: json['video_url'] as String? ?? '',
      hlsUrl: url('hls_url'),
      qualities: [
        if (json['qualities'] case final List list)
          for (final item in list)
            if (TvVideoQuality.fromJson(item) case final quality?) quality,
      ],
      soundUrl: url('sound_url'),
      author: json['author'] as String? ?? '',
      sourceUrl: url('source_url'),
    );
  }

  final String slug;

  /// "fireplace", "rain", "snow", …
  final String kind;

  /// A 1080p H.264 file, which every version of the app loops.
  final String videoUrl;

  /// Its HLS master: the fire, streamed while its file downloads.
  final String? hlsUrl;

  /// Its files, best first; this TV keeps one
  /// ([TvVideoQualityChoice.keptOf]).
  final List<TvVideoQuality> qualities;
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

  /// Every address it has: one that changes in the list is another fire.
  List<String> get addresses => [
        videoUrl,
        if (hlsUrl case final hls?) hls,
        for (final quality in qualities) quality.url,
        if (soundUrl case final sound?) sound,
      ];

  /// The video file [tv] keeps: its quality for [tv], else `video_url`.
  String keptVideoUrl(TvVideoCapabilities? tv) =>
      TvVideoQualityChoice.keptOf(qualities, tv)?.url ?? videoUrl;

  /// The files [tv] keeps: the video, then its sound if it has one.
  List<String> keptFiles(TvVideoCapabilities? tv) => [
        keptVideoUrl(tv),
        if (soundUrl case final sound?) sound,
      ];

  /// Its video's files, best first: a copy of any plays while the one
  /// kept downloads.
  List<String> get videoFiles =>
      {for (final quality in qualities) quality.url, videoUrl}.toList();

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
    this.isAppActive = true,
    this.hasSound = false,
  });

  /// The fire shows: lit in the corner, the station not a video.
  final bool fireBurns;
  final TvFireplaceSoundLevel level;

  /// The app is in front: out of it, the radio goes on alone.
  final bool isAppActive;

  /// The fire's sound is on this TV (downloaded).
  final bool hasSound;

  /// The crackle's volume now, 0 to 1; 0 keeps it silent and paused.
  /// Whatever the radio does (plays, pauses, buffers, nothing tuned): the
  /// fire is heard as long as it burns in the app in front.
  double get volume => fireBurns && isAppActive && hasSound ? level.share : 0;

  TvFireplaceSoundInputs copyWith({
    bool? fireBurns,
    TvFireplaceSoundLevel? level,
    bool? isAppActive,
    bool? hasSound,
  }) =>
      TvFireplaceSoundInputs(
        fireBurns: fireBurns ?? this.fireBurns,
        level: level ?? this.level,
        isAppActive: isAppActive ?? this.isAppActive,
        hasSound: hasSound ?? this.hasSound,
      );

  @override
  bool operator ==(Object other) =>
      other is TvFireplaceSoundInputs &&
      other.fireBurns == fireBurns &&
      other.level == level &&
      other.isAppActive == isAppActive &&
      other.hasSound == hasSound;

  @override
  int get hashCode =>
      Object.hash(fireBurns, level, isAppActive, hasSound);
}

/// Where the fire's files are (Apple TV's `BackgroundVideoStore.FilesState`).
enum TvFireplaceFiles {
  /// Not asked for (the fireplace is off in Settings), or no fire.
  idle,

  /// On their way ([TvFireplace.downloadProgress]); the fire shows once
  /// they are here.
  downloading,

  /// The fire shows from its stream while its file downloads
  /// ([TvFireplace.downloadProgress]); it plays from this TV once here.
  streaming,

  /// Here: the fire plays from this TV.
  ready,

  /// The last download failed and no copy is here: the fire stays out
  /// until a later try or a press of its row brings them.
  failed;

  /// The fire plays, from this TV or from its stream.
  bool get firePlays => this == ready || this == streaming;
}

/// The fireplace, as Apple TV's `Fireplace`: a fire's video looping,
/// muted, behind the list, the station page and the resting screen in
/// place of the pictures, and its crackle softly under the radio.
///
/// The crackle plays while the fire burns in the app in front, whether the
/// radio plays, pauses or buffers; it fades in and out in half a second
/// (the fire lit or put out, "Sunet șemineu" changed) and stops at once
/// when the app leaves the screen. A station
/// that is a video puts the fire out while it plays. Both play on
/// media_kit players of their own, which take no audio focus: the radio is
/// never ducked.
///
/// The files are downloaded into the app's cache folder
/// ([TvMediaFileCache]) when the listener lights the fire (or at launch if
/// it burns), and loop from there, the video at the quality this TV keeps
/// ([TvVideoQualityChoice]). Until the video is here, the fire shows from
/// its HLS stream, its sound first downloaded; the file takes the
/// stream's place where a loop ends ([TvFireplaceVideo]), and the video no
/// longer touches the network. A copy of the video already here plays
/// instead of the stream. A list without a stream (an older backend), or
/// a stream that does not come, shows the fire only once both files are
/// here. A download that fails with no fire showing leaves the fire out,
/// says so ([files]) and is tried again later.
class TvFireplace extends ChangeNotifier {
  TvFireplace._();

  static final instance = TvFireplace._();

  static const _listKey = 'tv.backgroundVideos';
  static const _filesKey = 'tv.backgroundVideos.files';
  static const _fadeDuration = Duration(milliseconds: 500);
  static const _fadeSteps = 10;

  final settings = TvFireplaceSettings.instance;
  final List<StreamSubscription<Object?>> _subscriptions = [];
  AppLifecycleListener? _lifecycle;
  bool _started = false;
  bool _wasBurning = false;

  /// After a failed download, the waits before the next tries (the last
  /// repeats).
  List<Duration> retryDelays = const [
    Duration(seconds: 30),
    Duration(minutes: 2),
    Duration(minutes: 10),
    Duration(minutes: 30),
  ];

  /// The fireplace the list offers, null until a list with one loads.
  TvBackgroundVideo? video;

  /// The fireplace whose files play now: the one before, while a new one
  /// the list offers downloads.
  TvBackgroundVideo? shown;

  /// Where the fire's files are, for the menu's row and Settings.
  TvFireplaceFiles files = TvFireplaceFiles.idle;

  /// How far the download is, 0 to 1, while [files] is downloading (both
  /// files) or streaming (the video).
  double downloadProgress = 0;

  TvMediaFileCache? _cache;
  Future<void>? _preparing;
  Timer? _retry;
  int _failures = 0;

  late final _video = TvFireplaceVideo(onChange: _onVideo);

  /// The fire's video, once its file or its stream is opened.
  VideoController? get videoController => _video.controller;

  /// The file's picture, under [videoController] until the stream's loop
  /// ends.
  VideoController? get incomingVideoController => _video.incoming;
  Player? _soundPlayer;
  String? _soundFile;

  bool _radioIsVideo = false;
  TvFireplaceSoundInputs _inputs = const TvFireplaceSoundInputs();
  double _soundVolume = 0;
  bool _soundPlays = false;
  Timer? _fade;

  /// The fire shows now: lit, its video ready, the station not a video.
  bool get isShowing => _fireBurns && videoController != null;

  bool get _fireBurns => settings.burns && !_radioIsVideo;

  /// Its row stands in the corners' menus: shown in Settings, and the
  /// station not a video, which keeps its own picture (the fire could not
  /// show).
  bool get showsButton => settings.isAvailable && !_radioIsVideo;

  /// The fire has a sound to set how loud: the backend's fireplaces are
  /// silent now, and "Sunet șemineu" then stands in no menu.
  bool get offersSound => (video ?? shown)?.soundUrl != null;

  /// The crackle plays now (for the e2e tests).
  bool get soundIsPlaying => _soundPlayer?.state.playing ?? false;

  /// The crackle's volume now, 0 to 1 (for the e2e tests).
  double get soundVolume => _soundVolume;

  /// What the crackle follows now.
  TvFireplaceSoundInputs get soundInputs => _inputs;

  /// The video file playing now, in the cache folder (for the e2e tests).
  String? get videoFile => _video.file;

  /// The stream playing now, while the file downloads (for the e2e tests).
  String? get videoStream => _video.stream;

  /// Starts following the settings, the radio and the app; Android TV only.
  void start() {
    if (_started) return;
    _started = true;
    final saved = _prefs.getString(_listKey);
    if (saved != null) video = _firstFireplace(saved);
    settings.addListener(_onSettings);
    final audio = GetIt.instance<AppAudioHandler>();
    _subscriptions.add(audio.isVideoMode.stream.listen((isVideo) {
      _radioIsVideo = isVideo;
      _update();
    }));
    _lifecycle = AppLifecycleListener(onStateChange: _onLifecycle);
    _inputs = _inputs.copyWith(level: settings.soundLevel);
    _wasBurning = settings.burns;
    // Lit at launch: the files kept from before play at once.
    if (settings.burns) unawaited(_prepare());
    unawaited(refresh());
  }

  /// Loads the list of videos, then the fire's files once the listener
  /// lit it: nobody else downloads them. A new fireplace downloads while
  /// the old one plays; with the fire out, the old files go.
  Future<void> refresh() async {
    await _fetchList();
    if (settings.burns) await _prepare();
  }

  /// The list of videos, kept for the next launch.
  Future<void> _fetchList() async {
    final hour = DateTime.now().millisecondsSinceEpoch ~/ 1000 ~/ 3600 * 3600;
    try {
      final response = await http
          .get(Uri.parse(
              '${CONSTANTS.API_BASE_URL}/background-videos/?timestamp=$hour'))
          .timeout(const Duration(seconds: 10));
      if (response.statusCode == 200) {
        unawaited(_prefs.setString(_listKey, response.body));
        final first = _firstFireplace(response.body);
        if (!listEquals(first?.addresses, video?.addresses)) {
          video = first;
          if (!settings.burns) await _dropFiles();
        }
      }
    } catch (e) {
      debugPrint('TvFireplace: refresh failed: $e');
    }
  }

  /// A download that failed, tried again at once (the menu's row).
  void retryNow() => unawaited(_prepare());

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
    final burns = settings.burns;
    if (burns && !_wasBurning) {
      unawaited(_prepare());
    } else if (!burns && _wasBurning) {
      _release();
    }
    _wasBurning = burns;
    _update();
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
    // Back in the app: a new list, or a try at files that failed.
    if (active) unawaited(refresh());
  }

  // MARK: - Files

  Future<TvMediaFileCache> _fileCache() async => _cache ??= TvMediaFileCache(
        folder: Directory('${(await getApplicationCacheDirectory()).path}'
            '/background_videos'),
        prefs: _prefs,
        key: _filesKey,
      );

  /// Brings the fire's files, from the cache or downloaded first, then
  /// opens them. One run at a time; a call meanwhile waits for it, then
  /// runs again if the list changed.
  Future<void> _prepare() async {
    _retry?.cancel();
    final running = _preparing;
    if (running != null) {
      await running;
      if (shown == video && files == TvFireplaceFiles.ready) return;
      final another = _preparing;
      if (another != null) return another;
    }
    final run = _bringFiles();
    _preparing = run;
    try {
      await run;
    } finally {
      if (_preparing == run) _preparing = null;
    }
  }

  Future<void> _bringFiles() async {
    // Lit without a fireplace in the list: the list asked for again (an
    // empty one may have been a moment's, as between a deploy's migration
    // and its seed); still none, a failed download, tried again later,
    // never a fire said to burn that does not show (Apple TV's
    // `bringFiles`).
    if (video == null) await _fetchList();
    final fire = video;
    if (fire == null) {
      if (videoController == null) _setFiles(TvFireplaceFiles.failed);
      _scheduleRetry();
      return;
    }
    final cache = await _fileCache();
    final tv = await TvVideoCapabilities.current();
    final kept = fire.keptVideoUrl(tv);
    final urls = fire.keptFiles(tv);
    // The progress shows only while no fire is here to show.
    if (videoController == null) _setFiles(TvFireplaceFiles.downloading);
    try {
      await _showWhileDownloading(fire, cache, kept, tv);
      // Streamed, the fire has its crackle first: it is small.
      final streams = files == TvFireplaceFiles.streaming;
      final order = streams ? urls.reversed.toList() : urls;
      final local = <String, String>{};
      for (final (index, url) in order.indexed) {
        local[url] = await cache.file(
          url,
          onProgress: (fraction) =>
              _onProgress(index, order.length, fraction, isVideo: url == kept),
        );
        if (url == fire.soundUrl && shown == fire) {
          await _openSound(local[url]);
        }
      }
      final streamsIt = shown == fire && videoStream != null;
      if (video != fire || !(settings.burns || streamsIt)) return;
      await _openPlayers(fire, local[kept]!, local[fire.soundUrl]);
      await cache.keepOnly(urls);
      _failures = 0;
    } catch (e) {
      debugPrint('TvFireplace: download failed: $e');
      if (videoController == null) _setFiles(TvFireplaceFiles.failed);
      _scheduleRetry();
    }
  }

  /// Shows [fire] while its [kept] video downloads: from a copy of its
  /// video already here (another quality), else from its stream; unless
  /// [kept] is here, or a fire shows already (an older one, or this one's
  /// stream).
  Future<void> _showWhileDownloading(
    TvBackgroundVideo fire,
    TvMediaFileCache cache,
    String kept,
    TvVideoCapabilities? tv,
  ) async {
    if (videoController != null || cache.cachedFile(kept) != null) return;
    MediaKit.ensureInitialized();
    final copy = fire.videoFiles.map(cache.cachedFile).nonNulls.firstOrNull;
    if (copy != null) return _openVideo(fire, copy);
    final hls = fire.hlsUrl;
    if (hls == null || !_fireBurns || !_inputs.isAppActive) return;
    final quality = TvVideoQualityChoice.streamedOf(
      fire.qualities,
      TvVideoQualityChoice.keptOf(fire.qualities, tv),
    );
    if (!await _video.openStream(hls, quality: quality)) return;
    shown = fire;
    _setFiles(TvFireplaceFiles.streaming);
    _update();
  }

  void _onProgress(
    int index,
    int count,
    double fraction, {
    required bool isVideo,
  }) {
    final progress = switch (files) {
      TvFireplaceFiles.downloading => (index + fraction) / count,
      TvFireplaceFiles.streaming when isVideo => fraction,
      _ => null,
    };
    if (progress == null) return;
    // Once a percent: the screens behind the fire rebuild each time.
    final moved = (progress * 100).round() != (downloadProgress * 100).round();
    downloadProgress = progress;
    if (moved) notifyListeners();
  }

  void _setFiles(TvFireplaceFiles state) {
    files = state;
    if (state == TvFireplaceFiles.downloading ||
        state == TvFireplaceFiles.streaming) {
      downloadProgress = 0;
    }
    notifyListeners();
  }

  void _scheduleRetry() {
    if (!settings.burns || retryDelays.isEmpty) return;
    final delay = retryDelays[math.min(_failures, retryDelays.length - 1)];
    _failures++;
    _retry?.cancel();
    _retry = Timer(delay, () {
      if (settings.burns) unawaited(_prepare());
    });
  }

  /// The fire put out (or its row hidden): no more tries. The files
  /// and the paused players (a stream too) stay for the next time it is
  /// lit.
  void _release() {
    _retry?.cancel();
    _failures = 0;
    if (files != TvFireplaceFiles.ready &&
        files != TvFireplaceFiles.streaming) {
      _setFiles(TvFireplaceFiles.idle);
    }
  }

  /// A new fireplace while it is off: the old files go.
  Future<void> _dropFiles() async {
    await _closePlayers();
    final cache = await _fileCache();
    final tv = await TvVideoCapabilities.current();
    await cache.keepOnly(video?.keptFiles(tv) ?? const []);
  }

  // MARK: - Players

  /// Opens [fire]'s local files, unless they play already. The video takes
  /// the place of what shows where its loop ends ([TvFireplaceVideo]);
  /// another fire's crackle comes with its picture. A fire before closes
  /// only once the new one stands in its place: the backdrop must never
  /// hold a player already gone.
  Future<void> _openPlayers(
    TvBackgroundVideo fire,
    String file,
    String? sound,
  ) async {
    MediaKit.ensureInitialized();
    if (shown == fire) await _openSound(sound);
    await _openVideo(fire, file);
    // Another change took its place, or it waits for the fire to be off
    // screen.
    if (_video.file != file) return;
    await _openSound(sound);
  }

  /// Shows [fire]'s video [file], at once or where the loop ends.
  Future<void> _openVideo(TvBackgroundVideo fire, String file) async {
    await _video.showFile(file);
    if (_video.file != file) return;
    shown = fire;
    _setFiles(TvFireplaceFiles.ready);
    _update();
  }

  /// Opens the crackle's [file], unless it plays already; null: none.
  Future<void> _openSound(String? file) async {
    if (file == _soundFile && (file == null || _soundPlayer != null)) return;
    MediaKit.ensureInitialized();
    final player = file == null ? null : await tvLoopPlayer(file);
    final before = _soundPlayer;
    _fade?.cancel();
    _soundPlays = false;
    _soundVolume = 0;
    _soundPlayer = player;
    _soundFile = file;
    _inputs = _inputs.copyWith(hasSound: player != null);
    _update();
    tvDisposePlayersLater([before]);
  }

  /// The fire's files went from the cache (a new fireplace listed while
  /// the fire is out): its players go with them.
  Future<void> _closePlayers() async {
    _fade?.cancel();
    final sound = _soundPlayer;
    _soundPlayer = null;
    _soundFile = null;
    shown = null;
    _soundPlays = false;
    _soundVolume = 0;
    _inputs = _inputs.copyWith(hasSound: false);
    if (files == TvFireplaceFiles.streaming) files = TvFireplaceFiles.idle;
    _video.close();
    tvDisposePlayersLater([sound]);
  }

  /// The fire's picture changed: a file in the stream's place means the
  /// fire plays from this TV.
  void _onVideo() {
    if (files == TvFireplaceFiles.streaming && _video.file != null) {
      files = TvFireplaceFiles.ready;
    }
    _update();
  }

  void _update() {
    final fireBurns = _fireBurns;
    _video.setOnScreen(isShowing && _inputs.isAppActive);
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
    _video.dispose();
    unawaited(_soundPlayer?.dispose());
    super.dispose();
  }
}
