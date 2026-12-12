import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../services/default_settings.dart';
import 'tv_fireplace.dart';

/// The picture behind the verse of the day.
enum TvVerseBackground {
  dayAndNight('Zi și noapte',
      'Imaginile Radio Creștin pentru ora din zi; după apus, cele de noapte.'),
  anyPicture('Aleatorie',
      'Oricare dintre imaginile Radio Creștin, indiferent de oră.'),
  versePicture('Imaginea versetului',
      'Imaginea aleasă pentru versetul zilei, când are una.');

  const TvVerseBackground(this.label, this.explanation);

  final String label;
  final String explanation;
}

/// "Oprit", "30 s", "5 min": a delay as Settings shows it.
String tvDelayLabel(Duration delay) {
  if (delay <= Duration.zero) return 'Oprit';
  if (delay.inSeconds < 60) return '${delay.inSeconds} s';
  return '${delay.inMinutes} min';
}

/// "21:00".
String tvHourLabel(int hour) => '${hour.toString().padLeft(2, '0')}:00';

SharedPreferences get _prefs => GetIt.instance<SharedPreferences>();

/// When the Android TV app rests, and what the verse of the day shows.
///
/// The same choices, defaults and keys as Apple TV's `AmbientSettings`
/// (`apple_tv/.../State/AmbientSettings.swift`): keep the two in step.
class TvAmbientSettings extends ChangeNotifier {
  TvAmbientSettings._() {
    _turnLyricsOnOnce();
    _load();
    Listenable.merge(flagDefaults).addListener(reload);
  }

  static final instance = TvAmbientSettings._();

  static const screensaverChoices = [0, 30, 60, 120, 300, 600, 900];
  static const pictureChoices = [30, 60, 120, 300];
  static const verseChoices = [0, 30, 60, 180, 300, 600, 900];

  // Each setting's default until the listener picks: its PostHog flag's,
  // else the app's own. Apple TV reads the same flags.

  /// "Pornește după": 5 min.
  static final screensaverDefault = FlagDefault(
    flagKey: 'default-screensaver-delay',
    builtInDefault: 300,
    fromVariant: FlagVariants.delay(screensaverChoices),
  );

  /// "Schimbă imaginea de fundal": every minute.
  static final pictureDefault = FlagDefault(
    flagKey: 'default-picture-interval',
    builtInDefault: 60,
    fromVariant: FlagVariants.delay(pictureChoices),
  );

  /// "Arată versetul": after 1 min.
  static final verseDelayDefault = FlagDefault(
    flagKey: 'default-verse-delay',
    builtInDefault: 60,
    fromVariant: FlagVariants.delay(verseChoices),
  );

  /// The verse's "Fundal": the pictures of the hour.
  static final verseBackgroundDefault = FlagDefault(
    flagKey: 'default-verse-background',
    builtInDefault: TvVerseBackground.dayAndNight,
    fromVariant: FlagVariants.named(TvVerseBackground.values),
  );

  /// "Versuri pe ecranul de redare": on.
  static final restingLyricsDefault = FlagDefault(
    flagKey: 'default-resting-lyrics',
    builtInDefault: true,
    fromVariant: FlagVariants.onOff,
  );

  static final List<FlagDefault> flagDefaults = [
    screensaverDefault,
    pictureDefault,
    verseDelayDefault,
    verseBackgroundDefault,
    restingLyricsDefault,
  ];

  static const _screensaverKey = 'tv.screensaverDelay';
  static const _pictureKey = 'tv.backgroundPictureInterval';
  static const _verseDelayKey = 'tv.verseDelay';
  static const _verseBackgroundKey = 'tv.verseBackground';
  static const _restingLyricsKey = 'tv.restingLyrics';
  static const _restingLyricsInMenuKey = 'tv.restingLyrics.inMenu';

  /// After how long without a press the screen rests ("Pornește după"),
  /// on every screen: into the picture, or a video into itself alone.
  late Duration screensaverDelay;

  /// How often another picture fades in.
  late Duration pictureInterval;

  /// After how long without a press, with nothing played, the verse shows.
  late Duration verseDelay;
  late TvVerseBackground verseBackground;

  /// "Versuri pe ecranul de redare": the resting screen shows the heard
  /// song's lyrics as it is sung; off, only a notice that it has some.
  late bool showsRestingLyrics;

  /// The words on the playing screen, on once for every TV as their
  /// switch moved into the menu under Settings (the user: "move verse
  /// display in the settings menu, and by default it should be enabled"),
  /// whatever the button it was before had left; then the listener's
  /// choice again. Apple TV's `restingLyricsInMenu`.
  static void _turnLyricsOnOnce() {
    if (_prefs.getBool(_restingLyricsInMenuKey) ?? false) return;
    unawaited(_prefs.setBool(_restingLyricsInMenuKey, true));
    unawaited(_prefs.remove(_restingLyricsKey));
  }

  /// The listener's choices, and the defaults where they made none.
  void _load() {
    Duration secs(String key, FlagDefault<int> fallback) =>
        Duration(seconds: _prefs.getInt(key) ?? fallback.value);
    screensaverDelay = secs(_screensaverKey, screensaverDefault);
    pictureInterval = secs(_pictureKey, pictureDefault);
    verseDelay = secs(_verseDelayKey, verseDelayDefault);
    verseBackground = TvVerseBackground.values.firstWhere(
      (v) => v.name == _prefs.getString(_verseBackgroundKey),
      orElse: () => verseBackgroundDefault.value,
    );
    showsRestingLyrics =
        _prefs.getBool(_restingLyricsKey) ?? restingLyricsDefault.value;
  }

  void setScreensaverDelay(int seconds) =>
      _setSeconds(_screensaverKey, seconds, (d) => screensaverDelay = d);

  void setPictureInterval(int seconds) =>
      _setSeconds(_pictureKey, seconds, (d) => pictureInterval = d);

  void setVerseDelay(int seconds) =>
      _setSeconds(_verseDelayKey, seconds, (d) => verseDelay = d);

  void setVerseBackground(TvVerseBackground value) {
    verseBackground = value;
    unawaited(_prefs.setString(_verseBackgroundKey, value.name));
    notifyListeners();
  }

  void setShowsRestingLyrics(bool on) {
    showsRestingLyrics = on;
    unawaited(_prefs.setBool(_restingLyricsKey, on));
    notifyListeners();
  }

  void _setSeconds(String key, int seconds, void Function(Duration) apply) {
    apply(Duration(seconds: seconds));
    unawaited(_prefs.setInt(key, seconds));
    notifyListeners();
  }

  /// Back to the defaults, after [TvSettingsDefaults.reset], or to new
  /// ones where the listener chose nothing.
  void reload() {
    _load();
    notifyListeners();
  }
}

/// The night modes: night hours (darker resting screens, [TvNightDim],
/// and night pictures), a screen that darkens after 10 s without a press,
/// and a sleep timer that pauses and turns the screen black. Apple TV's
/// `NightModes`.
class TvNightModes extends ChangeNotifier {
  TvNightModes._() {
    _load();
    _clock = Timer.periodic(const Duration(minutes: 1), (_) => _updateNight());
    Listenable.merge(flagDefaults).addListener(reload);
  }

  static final instance = TvNightModes._();

  static const sleepChoices = [0, 15, 30, 45, 60, 90, 120];
  static const startChoices = [19, 20, 21, 22, 23];
  static const endChoices = [5, 6, 7, 8];

  /// The darkness levels by their flag variant, in Settings' order:
  /// "Ușoară", "Medie", "Puternică", "Foarte puternică".
  static const dimByVariant = {
    'light': 0.25,
    'medium': 0.4,
    'strong': 0.55,
    'veryStrong': 0.7,
  };
  static final dimLevels = dimByVariant.values.toList();

  // Each setting's default until the listener picks: its PostHog flag's,
  // else the app's own. Apple TV reads the same flags.

  /// "Orele de noapte": on.
  static final nightHoursDefault = FlagDefault(
    flagKey: 'default-night-hours',
    builtInDefault: true,
    fromVariant: FlagVariants.onOff,
  );

  /// "Începe la": 21:00.
  static final nightStartDefault = FlagDefault(
    flagKey: 'default-night-start',
    builtInDefault: 21,
    fromVariant: FlagVariants.hour(startChoices),
  );

  /// "Se termină la": 06:00.
  static final nightEndDefault = FlagDefault(
    flagKey: 'default-night-end',
    builtInDefault: 6,
    fromVariant: FlagVariants.hour(endChoices),
  );

  /// "Întunecare": medium.
  static final nightDimDefault = FlagDefault(
    flagKey: 'default-night-dim',
    builtInDefault: 0.4,
    fromVariant: FlagVariants.among(dimByVariant),
  );

  static final List<FlagDefault> flagDefaults = [
    nightHoursDefault,
    nightStartDefault,
    nightEndDefault,
    nightDimDefault,
  ];

  static const _hasNightHoursKey = 'tv.hasNightHours';
  static const _nightStartKey = 'tv.nightStart';
  static const _nightEndKey = 'tv.nightEnd';
  static const _nightDimKey = 'tv.nightDim';

  Timer? _clock;
  Timer? _sleep;

  late bool hasNightHours;
  late int nightStart;
  late int nightEnd;
  late double nightDim;

  /// Within the night hours, now.
  bool isNightTime = false;

  /// The sleep timer's choice in minutes, 0 when off.
  int sleepMinutes = 0;
  DateTime? sleepsAt;

  /// The sleep timer ran out: the audio paused and the screen is black
  /// until a press.
  bool isAsleep = false;

  /// Pauses the audio when the sleep timer runs out; set by the shell.
  VoidCallback? onFallAsleep;

  /// The listener's choices, and the defaults where they made none.
  void _load() {
    hasNightHours =
        _prefs.getBool(_hasNightHoursKey) ?? nightHoursDefault.value;
    nightStart = _prefs.getInt(_nightStartKey) ?? nightStartDefault.value;
    nightEnd = _prefs.getInt(_nightEndKey) ?? nightEndDefault.value;
    nightDim = _prefs.getDouble(_nightDimKey) ?? nightDimDefault.value;
    _updateNight(notify: false);
  }

  /// Whether [hour] lies in the night from [start] to [end].
  static bool isNight(int hour, {required int start, required int end}) =>
      start > end ? hour >= start || hour < end : hour >= start && hour < end;

  void _updateNight({bool notify = true}) {
    final night = hasNightHours &&
        isNight(DateTime.now().hour, start: nightStart, end: nightEnd);
    if (night == isNightTime) return;
    isNightTime = night;
    if (notify) notifyListeners();
  }

  void setHasNightHours(bool on) {
    hasNightHours = on;
    unawaited(_prefs.setBool(_hasNightHoursKey, on));
    _updateNight(notify: false);
    notifyListeners();
  }

  void setNightStart(int hour) {
    nightStart = hour;
    unawaited(_prefs.setInt(_nightStartKey, hour));
    _updateNight(notify: false);
    notifyListeners();
  }

  void setNightEnd(int hour) {
    nightEnd = hour;
    unawaited(_prefs.setInt(_nightEndKey, hour));
    _updateNight(notify: false);
    notifyListeners();
  }

  void setNightDim(double level) {
    nightDim = level;
    unawaited(_prefs.setDouble(_nightDimKey, level));
    notifyListeners();
  }

  /// Arms the sleep timer for [minutes], or turns it off with 0.
  void setSleep(int minutes) {
    _sleep?.cancel();
    sleepMinutes = minutes;
    sleepsAt = minutes > 0
        ? DateTime.now().add(Duration(minutes: minutes))
        : null;
    if (minutes > 0) {
      _sleep = Timer(Duration(minutes: minutes), _fallAsleep);
    }
    notifyListeners();
  }

  void _fallAsleep() {
    sleepMinutes = 0;
    sleepsAt = null;
    isAsleep = true;
    onFallAsleep?.call();
    notifyListeners();
  }

  void wake() {
    if (!isAsleep) return;
    isAsleep = false;
    notifyListeners();
  }

  /// Whether the sleep timer runs: the Settings button turns pink.
  bool get sleepTimerRuns => sleepsAt != null;

  /// Back to the defaults, after [TvSettingsDefaults.reset], or to new
  /// ones where the listener chose nothing.
  void reload() {
    _load();
    notifyListeners();
  }

  @override
  void dispose() {
    _clock?.cancel();
    _sleep?.cancel();
    super.dispose();
  }
}

/// The settings' defaults, as Apple TV's `SettingsDefaults`: "Valori
/// implicite" puts them back, and a new [version] puts them back once, so
/// new defaults reach everyone. Favorites are not settings: they stay.
abstract final class TvSettingsDefaults {
  /// 3: the verse after 1 minute, not 5 (Apple TV's too).
  static const version = 3;
  static const _versionKey = 'tv.settingsVersion';

  static const keys = [
    // No longer read ("În player", now one delay for every screen): a
    // reset still clears what it left.
    'tv.playerIdleDelay',
    'tv.screensaverDelay',
    'tv.backgroundPictureInterval',
    'tv.verseDelay',
    'tv.verseBackground',
    'tv.restingLyrics',
    // No longer read ("Ecran întunecat", removed): a reset still clears
    // what it left.
    'tv.dimsScreen',
    'tv.hasNightHours',
    'tv.nightStart',
    'tv.nightEnd',
    'tv.nightDim',
    ...TvFireplaceSettings.keys,
  ];

  /// The defaults of the settings "Valori implicite" puts back, each from
  /// its PostHog flag (see [FlagDefault]).
  static List<FlagDefault> get flagDefaults => [
        ...TvAmbientSettings.flagDefaults,
        ...TvNightModes.flagDefaults,
        ...TvFireplaceSettings.flagDefaults,
      ];

  /// Puts the settings back once for a new [version]; call before the
  /// settings are first read.
  static Future<void> resetIfOutdated() async {
    if ((_prefs.getInt(_versionKey) ?? 0) >= version) return;
    await _clear();
    await _prefs.setInt(_versionKey, version);
  }

  /// "Valori implicite".
  static Future<void> reset() async {
    await _clear();
    TvAmbientSettings.instance.reload();
    TvNightModes.instance.reload();
    TvFireplaceSettings.instance.reload();
  }

  /// Every key at once: the stored values go on the call (the writes
  /// follow), so a choice made meanwhile is not cleared after it.
  static Future<void> _clear() =>
      Future.wait([for (final key in keys) _prefs.remove(key)]);
}
