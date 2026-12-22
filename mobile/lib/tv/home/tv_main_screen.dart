import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show ScrollCacheExtent;
import 'package:get_it/get_it.dart';
import 'package:media_kit/media_kit.dart' show SubtitleTrack;

import '../../appAudioHandler.dart';
import '../../queries/getStations.graphql.dart';
import '../../services/home_display.dart';
import '../../services/playlist_controller.dart';
import '../../services/station_data_service.dart';
import '../../services/video_subtitles.dart';
import '../../types/Station.dart';
import '../../widgets/snapshot_page_transitions.dart';
import '../ambient/tv_activity.dart';
import '../ambient/tv_ambient_settings.dart';
import '../ambient/tv_background_gallery.dart';
import '../ambient/tv_fireplace.dart';
import '../ambient/tv_fireplace_views.dart';
import '../ambient/tv_idle_layer.dart';
import '../ambient/tv_resting_screens.dart';
import '../player/tv_next_station_button.dart';
import '../player/tv_player_list_sheet.dart';
import '../player/tv_player_model.dart';
import '../player/tv_player_pane.dart';
import '../player/tv_player_sheets.dart';
import '../tv_playback_steps.dart';
import '../tv_theme.dart';
import '../tv_youtube_auto_advance.dart';
import '../widgets/tv_blurred_artwork.dart';
import '../widgets/tv_brand_mark.dart';
import '../widgets/tv_corner_button.dart';
import '../widgets/tv_corner_menu.dart';
import '../widgets/tv_menu.dart';
import '../widgets/tv_video_surface.dart';
import 'tv_home_focus.dart';
import 'tv_home_shelves.dart';
import 'tv_home_text.dart';
import 'tv_now_playing_item.dart';
import 'tv_station_tile.dart';

/// The Android TV app's home screen, as Apple TV's: the list of every
/// station, and over it, once a station is picked, its page.
///
/// The list is rows from under the brand (Favorite, "Pentru tine", the
/// categories, a grid closing it), over them, while a station is current,
/// what plays ([TvNowPlayingItem]), and Settings in the top right corner,
/// which Up from the first row (or from what plays) reaches. A press on
/// a card plays the station and opens its page: the player full screen,
/// no rows ([TvPlayerPane]). Back on the page goes back to the list, the
/// focus on the card it was opened from, the list scrolled as it was: the
/// list stays under the page, out of the focus's reach, rather than being
/// built again. The user asked for it: "when selecting one then open the
/// station page without the bottom list, then when pressing back go again
/// to the list and use the same focus as before".
///
/// A video or a TV plays full screen behind its page. After a while
/// without a press everything rests into the picture and the clock
/// ([TvIdleLayer]); a press there wakes it on the station page.
///
/// The rows (by category, a memory per row, the card menu, moving a
/// favorite) are Apple TV's `HomeShelves` and `StationShelfRow`.
class TvMainScreen extends StatefulWidget {
  const TvMainScreen({
    super.key,
    required this.onOpenSettings,
    required this.youtubeCountdown,
    required this.linkPlayed,
  });

  final VoidCallback onOpenSettings;

  /// The shell's YouTube auto-advance, shown by the "up next" card.
  final ValueListenable<TvYoutubeCountdown?> youtubeCountdown;

  /// Notifies when a station opened from the TV's home screen (its row,
  /// "Continue watching"): the playing screen comes once it plays.
  final Listenable linkPlayed;

  @override
  State<TvMainScreen> createState() => TvMainScreenState();
}

/// The favorite being moved, and the order to go back to on Back.
typedef _FavoriteMove = ({int stationId, List<String> original});

class TvMainScreenState extends State<TvMainScreen>
    with TickerProviderStateMixin {
  final _audio = GetIt.instance<AppAudioHandler>();
  final _data = GetIt.instance<StationDataService>();
  final _player = TvPlayerModel();
  final _playerFocus = TvPlayerFocus();
  final _rowsFocus = TvHomeFocus();
  final _list = ScrollController();

  /// What plays, over the rows, and Settings, top right, the fireplace
  /// and all the settings in its menu (the sleep timer is on the station
  /// page only).
  final _nowPlayingItem = FocusNode(debugLabel: 'list-now-playing');
  final _settingsButton = FocusNode(debugLabel: 'list-settings');
  final _fireplaceRow = FocusNode(debugLabel: 'list-menu-fireplace');
  final _fireplaceSoundRow = FocusNode(debugLabel: 'list-menu-fire-sound');
  final _allSettingsRow = FocusNode(debugLabel: 'list-menu-all-settings');

  /// The list's Settings menu: a press on Settings opens it.
  final _listSettingsMenu = TvCornerMenuController();

  /// A YouTube clip's "Sari peste", in place of the station's buttons,
  /// and "Postul următor" over its card.
  final _youtubeSkip = FocusNode(debugLabel: 'youtube-skip');
  final _nextStationButton = FocusNode(debugLabel: 'next-station');

  /// How far the station page shows over the list, 0 to 1 (Apple TV's
  /// 0.35 s fade): the list fades as an image, the page part by part.
  late final _pageShown = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 350));

  /// The station page shows, over the list.
  bool _onPage = false;

  /// What plays, over the rows, opened the page: Back gives it the focus
  /// back, not a card.
  bool _openedFromNowPlaying = false;

  final _restNow = ValueNotifier<int>(0);
  final List<StreamSubscription<Object?>> _subscriptions = [];

  List<Station> _ordered = const [];
  List<String> _favorites = const [];
  List<String> _hidden = const [];
  HomeDisplay _display = const HomeDisplay();
  List<Query$GetStations$station_groups> _groups = const [];
  List<TvShelf> _shelves = const [];
  _FavoriteMove? _move;

  /// The row of the card in focus, or last in focus: kept up when rows
  /// come or go (the first favorite adds "Favorite" over the others), and
  /// where Back from the page lands.
  String? _focusedRowId;

  /// A card of a row under the first one holds the focus: the list has
  /// scrolled, its buttons are out of sight, and Back goes to its top.
  bool _pastFirstRow = false;

  /// Until the first card takes the focus: the list opens on its first
  /// row's first card once there are rows, which may come after the
  /// first frame.
  bool _opening = true;
  TvRest _rest = TvRest.none;

  static const _perGridLine = 6;

  @override
  void initState() {
    super.initState();
    _ordered = _data.orderedStations.value;
    _favorites = _data.favoriteStationSlugs.value;
    _hidden = _data.hiddenStationSlugs.value;
    _groups = _data.stationGroups.value;
    _display = _data.homeDisplay.value;
    _rebuildShelves();
    _listen(_data.orderedStations.stream, (s) => _ordered = s);
    _listen(_data.favoriteStationSlugs.stream, (s) => _favorites = s);
    _listen(_data.hiddenStationSlugs.stream, (s) => _hidden = s);
    _listen(_data.stationGroups.stream, (s) => _groups = s);
    _listen(_data.homeDisplay.stream, (d) => _display = d);
    _player.addListener(_onPlayer);
    widget.linkPlayed.addListener(_restOncePlaying);
    TvActivity.instance.addListener(_onActivity);
    for (final (i, node) in _playerFocus.controls.indexed) {
      node.addListener(() {
        if (node.hasFocus) _playerFocus.lastControl = i;
      });
    }
    for (final node in [
      _nowPlayingItem,
      _settingsButton,
      _fireplaceRow,
      _fireplaceSoundRow,
      _allSettingsRow,
    ]) {
      node.addListener(() {
        if (!node.hasFocus) return;
        setState(() => _pastFirstRow = false);
        _scrollList(0);
      });
    }
    TvNightModes.instance.addListener(_onNightModes);
    TvFireplace.instance.addListener(_onFireplace);
    TvBackgroundGallery.instance.forceNight(TvNightModes.instance.isNightTime);
    WidgetsBinding.instance.addPostFrameCallback((_) => _openOnList());
  }

  /// The fireplace's rows come and go with Settings and with a video
  /// station; the fire, lit or put out, changes what the resting screen
  /// does. On the list, a row gone while in focus gives it to Settings,
  /// and a menu left without rows closes.
  void _onFireplace() {
    final menu = _listMenu;
    if ([_fireplaceRow, _fireplaceSoundRow, _allSettingsRow]
        .any((row) => row.hasFocus && !menu.contains(row))) {
      _settingsButton.requestFocus();
    }
    if (menu.isEmpty) _listSettingsMenu.close();
    _keepMenuFocusShown();
    if (mounted) setState(() {});
  }

  /// The rows of the station page's menu on screen now, top to bottom.
  List<TvMenuRow> get _menuRows => TvPlayerFocus.menuShown(
        station: _player.station,
        isVideo: _player.isVideoMode,
        hasSubtitles: _player.hasSubtitles,
        hasFireplace: TvFireplace.instance.showsButton,
        fireIsLit: TvFireplaceSettings.instance.isOn,
        fireHasSound: TvFireplace.instance.offersSound,
      );

  /// A row of the station page's menu gone while in focus (the fireplace
  /// hidden, a video's subtitles gone, the words of a station turned
  /// video): Settings takes the focus, the menu open under it.
  void _keepMenuFocusShown() {
    final shown = _menuRows;
    final lost = _playerFocus.menu.entries
        .any((row) => row.value.hasFocus && !shown.contains(row.key));
    if (lost) _playerFocus.settings.requestFocus();
  }

  /// A press on Settings, as Apple TV's: its menu opens, the focus on its
  /// first row once it is in; a press while it is open closes it. Without
  /// rows (the list's, with the fireplace hidden), all the settings open.
  void _pressSettings(
      TvCornerMenuController menu, List<FocusNode> rows) {
    if (rows.isEmpty) {
      widget.onOpenSettings();
    } else if (menu.isOpen) {
      menu.close();
    } else {
      menu.open();
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && menu.isOpen) rows.first.requestFocus();
      });
    }
  }

  void _pressPageSettings() => _pressSettings(_playerFocus.settingsMenu,
      [for (final row in _menuRows) _playerFocus.menu[row]!]);

  void _pressListSettings() => _pressSettings(_listSettingsMenu, _listMenu);

  /// The fire shows behind the resting screen: it rests as a video does,
  /// the chrome sliding away over it.
  bool get _restsOverFire =>
      _rest == TvRest.picture && TvFireplace.instance.isShowing;

  void _listen<T>(Stream<T> stream, void Function(T) apply) {
    _subscriptions.add(stream.listen((value) {
      if (!mounted) return;
      setState(() {
        apply(value);
        _rebuildShelves();
      });
      _keepFocusedRowInView();
      _openOnList();
    }));
  }

  /// The list opens on its first card, once there is one.
  void _openOnList() {
    if (!mounted || !_opening || _onPage || _shelves.isEmpty) return;
    _opening = false;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && !_onPage) _focusRow(0);
    });
  }

  void _keepFocusedRowInView() {
    final id = _focusedRowId;
    if (_onPage || id == null) return;
    final row = _shelves.indexWhere((s) => s.id == id);
    if (row < 0) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _scrollList(_rowOffset(row));
    });
  }

  void _onPlayer() {
    if (_restsOncePlaying && _player.isPlaying) _restNowPlaying();
    _keepControlFocusShown();
    _keepMenuFocusShown();
    _seatPlayIfPageChanged();
    if (mounted) setState(() {});
  }

  /// A control gone from the page takes its focus with it, to play: a
  /// radio after a playlist has no progress bar nor playlist line, a song
  /// without a rating no like and dislike.
  void _keepControlFocusShown() {
    final controls = _playerFocus.controls;
    final shown = _shownControls;
    final onPlaylistParts =
        _playerFocus.scrubber.hasFocus || _playerFocus.playlistLine.hasFocus;
    final lostControl = controls.indexed
        .any((control) => control.$2.hasFocus && !shown.contains(control.$1));
    if ((onPlaylistParts && !_player.isPlaylist) || lostControl) {
      controls[TvPlayerFocus.play].requestFocus();
    }
  }

  void _onNightModes() {
    TvBackgroundGallery.instance.forceNight(TvNightModes.instance.isNightTime);
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    for (final s in _subscriptions) {
      s.cancel();
    }
    TvNightModes.instance.removeListener(_onNightModes);
    TvFireplace.instance.removeListener(_onFireplace);
    TvActivity.instance.removeListener(_onActivity);
    widget.linkPlayed.removeListener(_restOncePlaying);
    _linkRest?.cancel();
    _player.removeListener(_onPlayer);
    _player.dispose();
    _playerFocus.dispose();
    _rowsFocus.dispose();
    _list.dispose();
    _nowPlayingItem.dispose();
    _settingsButton.dispose();
    _fireplaceRow.dispose();
    _fireplaceSoundRow.dispose();
    _allSettingsRow.dispose();
    _listSettingsMenu.dispose();
    _youtubeSkip.dispose();
    _nextStationButton.dispose();
    _pageShown.dispose();
    _restNow.dispose();
    super.dispose();
  }

  // MARK: - Rows

  void _rebuildShelves() {
    final hidden = _hidden.toSet();
    final all = [
      for (final s in _ordered)
        if (!hidden.contains(s.slug)) s,
    ];
    // The station filter first (`all`), then Settings' categories and
    // layout: the one place the rows come from.
    _shelves = TvHomeShelves.arrange(
      TvHomeShelves.build(
        all: all,
        favorites: _data.favoritesIn(all),
        groups: _groups,
        perGridLine: _perGridLine,
      ),
      _display,
      perGridLine: _perGridLine,
    );
    _rowsFocus.keepOnly(
      cards: {
        for (final shelf in _shelves)
          for (final s in shelf.stations)
            TvHomeFocus.cardKey(shelf.id, s.id as int),
      },
      rows: {for (final shelf in _shelves) shelf.id},
    );
  }

  /// From the top of the screen to what plays, or the first row: under
  /// the brand and Settings, with the room its name takes when selected
  /// (Apple TV's 196 points, halved).
  static const _listTop = 98.0;

  /// What plays shows over the rows.
  bool get _showsNowPlaying => _player.station != null;

  /// From the top of the screen to the first row.
  double get _rowsTop =>
      _listTop + (_showsNowPlaying ? TvNowPlayingItem.room : 0);

  /// Under the last row, so the list shows it ends (Apple TV's 80 points,
  /// halved).
  static const _roomUnderLastRow = 40.0;

  double _rowHeight(TvShelf shelf) => shelf.showsTitle
      ? TvLook.rowHeight
      : TvLook.rowHeight - TvLook.rowTitleHeight - TvLook.rowTitleGap;

  double _rowTop(int index) {
    var top = _rowsTop;
    for (var i = 0; i < index; i++) {
      top += _rowHeight(_shelves[i]);
    }
    return top;
  }

  TvPlayback _playbackOf(Station station) {
    if (_player.station?.id != station.id) return TvPlayback.notCurrent;
    return _player.isPlaying || _player.isLoading
        ? TvPlayback.playing
        : TvPlayback.paused;
  }

  // MARK: - Pressing and holding a card

  void _press(Station station, TvShelf shelf) {
    if (_move != null) {
      _endMove();
      return;
    }
    void tuneIn() => _tuneIn(station, shelf);
    final isCurrent = _player.station?.id == station.id;
    // A playing video's card: straight to the video.
    if (isCurrent && _player.isVideoMode && _player.showsPause) {
      _openPage();
      _restNow.value++;
      return;
    }
    switch (TvStationPress.of(station, _playbackOf(station))) {
      case TvStationPress.tuneIn:
        tuneIn();
      case TvStationPress.resume:
        _audio.play();
      case TvStationPress.openPlayer:
        if (!isCurrent) tuneIn();
    }
    // Its page, play in focus; and a while later, with no press, the
    // screen rests too ([TvIdleInputs.afterTuneIn]).
    _openPage(station: station);
    _afterTuneIn = true;
  }

  /// Plays [station] as picked in [shelf]: next and previous walk that row.
  /// It shows at once, the player getting it after the frame.
  void _tuneIn(Station station, TvShelf? shelf) =>
      TvPlaybackSteps.tuneIn(station,
          fromFavorites: shelf?.kind == TvShelfKind.favorites,
          fromGroup: shelf?.groupSlug);

  /// A press on what plays: its page, play in focus. Shown but not playing
  /// (paused, or the one heard last before the app opened), it plays
  /// first, in the row it was picked in, so next and previous walk that
  /// row, as Apple TV's `pressNowPlaying` (the user: "when i get back and
  /// i press on it, it's not starting that exact station").
  void _pressNowPlaying() {
    final station = _player.station;
    if (station == null) return;
    _playNowPlaying(station);
    _openPage(station: station);
  }

  /// Plays [station], what shows, unless it plays already; also from the
  /// verse's button, under the resting screen ([TvIdleLayer.onPlayLast]).
  void _playNowPlaying(Station station) {
    if (_player.showsPause) return;
    // A paused playlist goes on with its item, where it stopped.
    if (_player.isPlaylist && _audio.isPlaylistMode) {
      _audio.play();
    } else {
      _tuneIn(station, _shelfOf(station));
    }
    _afterTuneIn = true;
  }

  /// OK on the verse's button: the station heard last plays, the screen
  /// resting on, its playing screen in the verse's place.
  void _playLast() {
    final station = _player.station;
    if (station != null) _playNowPlaying(station);
  }

  /// The row [station] plays in: the one it was picked in (its favorites,
  /// its category, or the whole list's), else, as Apple TV's
  /// `linkedStation`, "Favorite" for a favorite, else the first category
  /// row that lists it.
  TvShelf? _shelfOf(Station station) {
    final rows = [
      for (final shelf in _shelves)
        if (shelf.stations.any((s) => s.id == station.id)) shelf,
    ];
    final fromFavorites = _data.startedFromFavorites;
    final fromGroup = _data.startedFromGroup;
    bool pickedIn(TvShelf shelf) =>
        (shelf.kind == TvShelfKind.favorites) == fromFavorites &&
        shelf.groupSlug == fromGroup;
    return rows.where(pickedIn).firstOrNull ??
        rows.where((s) => s.kind != TvShelfKind.forYou).firstOrNull ??
        rows.firstOrNull;
  }

  // MARK: - The station page

  /// The page opens over the list, play in focus. The card that held the
  /// focus is remembered ([_focusedRowId], [TvHomeFocus.remembered]).
  /// [station]: the one just picked, before the player knows it.
  void _openPage({Station? station}) {
    if (station == null && _player.station == null) return;
    if (!_onPage) _openedFromNowPlaying = _nowPlayingItem.hasFocus;
    setState(() => _onPage = true);
    _seatsPlayUntil = DateTime.now().add(_settling);
    // Once more after the fade, should the focus have slipped.
    _pageShown.forward().then((_) => _seatPlayIfSettling());
    // Focusable first: the page comes out of ExcludeFocus with this frame.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _onPage) _focusPlayButton();
    });
  }

  /// Until when an opened page keeps play in focus while it settles: the
  /// station just picked takes over the player, and a playlist's page
  /// adds its progress bar and its line over the buttons (the user: "when
  /// starting a station and going to the station page, focus on the
  /// play/pause button directly"). A key ends it.
  DateTime? _seatsPlayUntil;
  static const _settling = Duration(milliseconds: 1500);

  /// The station and the parts of its page, to see them change.
  String _pageLayout = '';

  void _seatPlayIfPageChanged() {
    final layout = '${_player.station?.id}/${_player.isPlaylist}/'
        '$_hasScrubber/${_player.youtubeItem?.id}';
    if (layout == _pageLayout) return;
    _pageLayout = layout;
    WidgetsBinding.instance.addPostFrameCallback((_) => _seatPlayIfSettling());
  }

  void _seatPlayIfSettling() {
    final until = _seatsPlayUntil;
    final settling = until != null && DateTime.now().isBefore(until);
    // Also when what held the focus went with the old station's page (a
    // YouTube card left for a station with buttons): the user wants "the
    // same flow while going through the channels".
    if (!settling && !_focusWentAway) return;
    final play = _playerFocus.controls[TvPlayerFocus.play];
    // A sheet over the page: the focus stays where it is.
    if (!mounted || !_onPage || _rest != TvRest.none) return;
    if (ModalRoute.of(context)?.isCurrent != true) return;
    // A YouTube clip's card in place of the buttons: its "Sari peste",
    // once the buttons it replaced took their focus with them.
    if (!_onScreen(play)) {
      if (_focusWentAway && _onScreen(_youtubeSkip)) {
        _youtubeSkip.requestFocus();
      }
      return;
    }
    if (play.hasFocus) return;
    _focusPlayButton();
  }

  /// [node]'s control is on screen: a node keeps the context of a control
  /// gone.
  static bool _onScreen(FocusNode node) => node.context?.mounted ?? false;

  /// The control in focus left the screen: the focus fell back to a scope.
  static bool get _focusWentAway {
    final focus = FocusManager.instance.primaryFocus;
    return focus == null ||
        focus is FocusScopeNode ||
        !(focus.context?.mounted ?? false);
  }

  /// The station after what plays, as the channel key goes.
  Station? get _nextStation {
    final String? slug = _player.station?.slug;
    return slug == null ? null : _data.getNextStation(slug);
  }

  /// A YouTube page, its own routes (the user: "same flow while going
  /// through the channels"): Up from "Sari peste" to "Postul următor",
  /// Up from there to "Toate posturile", and back down; no move across to
  /// the corner, which a move by the screen's geometry reached first.
  KeyEventResult _youtubeArrow(FocusNode from, TraversalDirection to) {
    final hasNext = _onScreen(_nextStationButton);
    switch (to) {
      case TraversalDirection.up when from == _youtubeSkip && hasNext:
        _nextStationButton.requestFocus();
      case TraversalDirection.up:
        _playerFocus.back.requestFocus();
      case TraversalDirection.down when from == _nextStationButton:
        _youtubeSkip.requestFocus();
      default:
        break;
    }
    return KeyEventResult.handled;
  }

  /// Down from the top line: play, or on a YouTube page what stands in for
  /// the buttons.
  void _focusUnderTopLine() {
    final play = _playerFocus.controls[TvPlayerFocus.play];
    if (_onScreen(play)) {
      play.requestFocus();
    } else if (_onScreen(_nextStationButton)) {
      _nextStationButton.requestFocus();
    } else if (_onScreen(_youtubeSkip)) {
      _youtubeSkip.requestFocus();
    }
  }

  /// "Postul următor" over a YouTube card: that station, on this page,
  /// play in focus once its buttons come.
  void _tuneInNext(Station next) {
    _seatsPlayUntil = DateTime.now().add(_settling);
    TvPlaybackSteps.tuneIn(next);
  }

  /// Back on the page: the list, the focus back on the card it had (or on
  /// what plays, which opened it), the list scrolled as it was.
  void _closePage() {
    setState(() => _onPage = false);
    _pageShown.reverse();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || _onPage) return;
      if (_openedFromNowPlaying && _showsNowPlaying) {
        _nowPlayingItem.requestFocus();
        return;
      }
      final row = _shelves.indexWhere((s) => s.id == _focusedRowId);
      if (_shelves.isNotEmpty) _focusRow(row < 0 ? 0 : row);
    });
  }

  /// Opened from the TV's home screen to listen or watch: its page, then
  /// the playing screen (the video alone, or the radio's) once it plays,
  /// as Apple TV's Top Shelf; not if it hasn't started within half a
  /// minute.
  bool _restsOncePlaying = false;
  Timer? _linkRest;

  /// The link is being tuned in: from 400 ms on (a station playing before
  /// has stopped by then, as Apple TV waits) the first moment it plays.
  void _restOncePlaying() {
    _opening = false;
    _openPage(station: _audio.currentStation.valueOrNull);
    _linkRest?.cancel();
    _linkRest = Timer(const Duration(milliseconds: 400), () {
      if (!mounted) return;
      _restsOncePlaying = true;
      _linkRest =
          Timer(const Duration(seconds: 30), () => _restsOncePlaying = false);
      if (_player.isPlaying) _restNowPlaying();
    });
  }

  void _restNowPlaying() {
    _restsOncePlaying = false;
    _linkRest?.cancel();
    if (_rest != TvRest.none) return;
    if (ModalRoute.of(context)?.isCurrent != true) return;
    _restNow.value++;
  }

  /// A card tuned a station in, and nothing was pressed since: the screen
  /// rests sooner, as on Apple TV.
  bool _afterTuneIn = false;

  /// A key ends the rest after a tune-in, and the opening's wait for the
  /// first card ([_opening]); a move of the focus alone does not.
  void _onActivity() {
    if (TvActivity.instance.lastKey == null) return;
    _afterTuneIn = false;
    _opening = false;
    _seatsPlayUntil = null;
  }

  /// The resting screen woke: its station page, play in focus, whatever
  /// woke it (the user: "when coming back from the screen saver or from
  /// the video, focus on the play button all the time"), from where Back
  /// goes to the list ("when in screen saver and pressing back, go to the
  /// station page again, and another back will go to the list"). False
  /// with no station: the focus goes back where it was, on the list.
  bool _woke() {
    if (_player.station == null) return false;
    _openPage();
    return true;
  }

  void _focusPlayButton() {
    _playerFocus.lastControl = TvPlayerFocus.play;
    _playerFocus.controls[TvPlayerFocus.play].requestFocus();
  }

  void _hold(Station station, TvShelf shelf) {
    final String title = station.title;
    if (_move != null) {
      showTvMenu(context, title: title, items: [
        TvMenuItem(
            label: 'Lasă aici', icon: Icons.check_rounded, onSelect: _endMove),
        TvMenuItem(
            label: 'Pune înapoi',
            icon: Icons.undo_rounded,
            onSelect: _giveUpMove),
      ]);
      return;
    }
    final isFavorite = _favorites.contains(station.slug);
    final inFavorites = shelf.kind == TvShelfKind.favorites;
    showTvMenu(context, title: title, items: [
      if (inFavorites && shelf.stations.length > 1)
        TvMenuItem(
          label: 'Mută',
          icon: Icons.swap_horiz_rounded,
          onSelect: () => _beginMove(station),
        ),
      if (inFavorites && shelf.stations.first.id != station.id)
        TvMenuItem(
          label: 'Mută pe primul loc',
          icon: Icons.first_page_rounded,
          onSelect: () => _carry(station, to: 0),
        ),
      TvMenuItem(
        label: isFavorite ? 'Elimină din favorite' : 'Adaugă la favorite',
        icon: isFavorite
            ? Icons.heart_broken_rounded
            : Icons.favorite_border_rounded,
        onSelect: () => _audio.setStationIsFavorite(station, !isFavorite),
      ),
    ]);
  }

  void _beginMove(Station station) => setState(() => _move = (
        stationId: station.id as int,
        original: List.of(_favorites),
      ));

  void _endMove() => setState(() => _move = null);

  void _giveUpMove() {
    final move = _move;
    if (move == null) return;
    _data.setFavoriteOrder(move.original);
    setState(() => _move = null);
  }

  /// Puts [station] at [to] among the favorites as shown.
  void _carry(Station station, {required int to}) {
    final shelf = _shelves.firstWhere((s) => s.kind == TvShelfKind.favorites);
    final shown = [for (final s in shelf.stations) s.slug as String];
    final from = shown.indexOf(station.slug);
    final target = to.clamp(0, shown.length - 1);
    if (from < 0 || from == target) return;
    shown.insert(target, shown.removeAt(from));
    _data.setFavoriteOrder(shown);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _scrollRowTo(shelf.id, target);
    });
  }

  // MARK: - Focus

  /// Where the focus goes when the control that had it is gone: play on
  /// the page, else the list's first card (Settings with no rows).
  void _focusSomewhere() {
    if (!mounted) return;
    if (_onPage) {
      _playerFocus.controls[_playerFocus.lastControl].requestFocus();
    } else if (_shelves.isNotEmpty) {
      _focusRow(0);
    } else {
      _settingsButton.requestFocus();
    }
  }

  /// Up from the first row: what plays while a station is current, else
  /// Settings.
  void _focusAboveRows() =>
      (_showsNowPlaying ? _nowPlayingItem : _settingsButton).requestFocus();

  /// Down from the corner: what plays, else the first row.
  void _focusUnderCorner() {
    if (_showsNowPlaying) {
      _nowPlayingItem.requestFocus();
    } else if (_shelves.isNotEmpty) {
      _focusRow(0);
    }
  }

  void _focusRow(int row, {double? fromX}) {
    final shelf = _shelves[row];
    final index =
        _rowsFocus.remembered[shelf.id] ?? _nearestCard(shelf, fromX) ?? 0;
    final clamped = index.clamp(0, shelf.stations.length - 1);
    _scrollList(_rowOffset(row));
    _scrollRowTo(shelf.id, clamped);
    _rowsFocus.card(shelf.id, shelf.stations[clamped].id as int).requestFocus();
  }

  int? _nearestCard(TvShelf shelf, double? x) {
    if (x == null) return null;
    int? best;
    var bestDistance = double.infinity;
    for (final (i, s) in shelf.stations.indexed) {
      final node = _rowsFocus.card(shelf.id, s.id as int);
      if (node.context == null) continue;
      final distance = (node.rect.center.dx - x).abs();
      if (distance < bestDistance) {
        bestDistance = distance;
        best = i;
      }
    }
    return best;
  }

  /// The list's scroll that shows [row], as Apple TV's: every focused
  /// row's cards stand where the first row's do at the top of the list
  /// (closer to the end, the list stops at its end). The first row keeps
  /// what plays in sight over it.
  double _rowOffset(int row) => row == 0
      ? 0
      : _rowTop(row) +
          _cardsInset(_shelves[row]) -
          _listTop -
          _cardsInset(_shelves.first);

  /// From a row's top to its cards': its title, then the room the card in
  /// focus grows into.
  static double _cardsInset(TvShelf shelf) =>
      (shelf.showsTitle ? TvLook.rowTitleHeight + TvLook.rowTitleGap : 0) +
      TvLook.rowFocusRoom;

  void _scrollList(double offset) {
    if (!_list.hasClients) return;
    final target = offset.clamp(0.0, _list.position.maxScrollExtent);
    if ((target - _list.offset).abs() < 1) return;
    _list.animateTo(target,
        duration: const Duration(milliseconds: 350),
        curve: Curves.easeOutCubic);
  }

  void _scrollRowTo(String rowId, int index) {
    final scroll = _rowsFocus.row(rowId);
    if (!scroll.hasClients) return;
    final position = scroll.position;
    const step = TvLook.tileSide + TvLook.tileSpacing;
    final left = index * step;
    final room = position.viewportDimension - 2 * TvLook.margin;
    var target = position.pixels;
    if (left < target) target = left;
    if (left + TvLook.tileSide > target + room) {
      target = left + TvLook.tileSide - room;
    }
    target = target.clamp(0.0, position.maxScrollExtent);
    if (target == position.pixels) return;
    scroll.animateTo(target,
        duration: const Duration(milliseconds: 250),
        curve: Curves.easeOutCubic);
  }

  void _cardFocused(int row, int index) {
    _opening = false;
    final shelf = _shelves[row];
    _rowsFocus.remembered[shelf.id] = index;
    _focusedRowId = shelf.id;
    if (_pastFirstRow != row > 0) setState(() => _pastFirstRow = row > 0);
    _scrollList(_rowOffset(row));
    _scrollRowTo(shelf.id, index);
  }

  KeyEventResult _cardArrow(int row, int index, TraversalDirection to) {
    final shelf = _shelves[row];
    final x = _rowsFocus
        .card(shelf.id, shelf.stations[index].id as int)
        .rect
        .center
        .dx;
    switch (to) {
      case TraversalDirection.left || TraversalDirection.right:
        final target = index + (to == TraversalDirection.left ? -1 : 1);
        if (_move != null) {
          _carry(shelf.stations[index], to: target);
        } else if (target >= 0 && target < shelf.stations.length) {
          _rowsFocus
              .card(shelf.id, shelf.stations[target].id as int)
              .requestFocus();
        }
      case TraversalDirection.up:
        if (_move != null) break;
        row > 0 ? _focusRow(row - 1, fromX: x) : _focusAboveRows();
      case TraversalDirection.down:
        if (_move != null) break;
        if (row + 1 < _shelves.length) _focusRow(row + 1, fromX: x);
    }
    return KeyEventResult.handled;
  }

  /// "Sunet șemineu" stands under the fire's row: the fire is lit and has
  /// a sound.
  static bool get _showsFireplaceSound =>
      TvFireplaceSettings.instance.isOn && TvFireplace.instance.offersSound;

  /// The list's menu under Settings, top to bottom, as Apple TV's
  /// `HomeListHeader`: the fireplace while it can show (and how loud it
  /// crackles, [_showsFireplaceSound]), and all the settings; without the
  /// fireplace there is nothing to open.
  List<FocusNode> get _listMenu => TvFireplace.instance.showsButton
      ? [
          _fireplaceRow,
          if (_showsFireplaceSound) _fireplaceSoundRow,
          _allSettingsRow,
        ]
      : const [];

  /// Settings, on the list: Down into its menu when it is open, else to
  /// what plays (or the first row); alone on its line, nothing sideways.
  KeyEventResult _settingsArrow(TraversalDirection to) {
    if (to == TraversalDirection.down) {
      final menu = _listMenu;
      if (_listSettingsMenu.isOpen && menu.isNotEmpty) {
        menu.first.requestFocus();
      } else {
        _focusUnderCorner();
      }
    }
    return KeyEventResult.handled;
  }

  /// A row of the list's menu: Up and Down along the rows one at a time,
  /// Up from the first back to Settings (the menu stays open), Down from
  /// the last to the list; sideways it stays.
  KeyEventResult _listMenuArrow(FocusNode row, TraversalDirection to) {
    final menu = _listMenu;
    final at = menu.indexOf(row);
    switch (to) {
      case TraversalDirection.up when at > 0:
        menu[at - 1].requestFocus();
      case TraversalDirection.up:
        _settingsButton.requestFocus();
      case TraversalDirection.down when at >= 0 && at < menu.length - 1:
        menu[at + 1].requestFocus();
      case TraversalDirection.down:
        _focusUnderCorner();
      default:
        break;
    }
    return KeyEventResult.handled;
  }

  /// What plays: Up to Settings, Down to the first row.
  KeyEventResult _nowPlayingArrow(TraversalDirection to) {
    switch (to) {
      case TraversalDirection.up:
        _settingsButton.requestFocus();
      case TraversalDirection.down when _shelves.isNotEmpty:
        _focusRow(0);
      default:
        break;
    }
    return KeyEventResult.handled;
  }

  /// The player's controls that show now, in order.
  List<int> get _shownControls {
    final canRate = !_player.isPlaylist && (_player.station?.songId ?? -1) > 0;
    return [
      TvPlayerFocus.previous,
      TvPlayerFocus.play,
      TvPlayerFocus.next,
      if (canRate) ...[TvPlayerFocus.like, TvPlayerFocus.dislike],
    ];
  }

  /// The playing item of a playlist has a length to move through.
  bool get _hasScrubber => _player.isPlaylist && TvPlaybackSteps.canSeek;

  KeyEventResult _playerArrow(TvSpot spot, int index, TraversalDirection to) {
    switch (spot) {
      case TvSpot.control:
        final shown = _shownControls;
        final at = shown.indexOf(index);
        switch (to) {
          case TraversalDirection.left when at > 0:
            _playerFocus.controls[shown[at - 1]].requestFocus();
          case TraversalDirection.right when at < shown.length - 1:
            _playerFocus.controls[shown[at + 1]].requestFocus();
          // Up: a playlist item's progress bar, else the playlist's line,
          // else the top line, on "Toate posturile" (the user: "when going
          // up, focus on toate posturile button"). Right past the last
          // button goes nowhere, as on Apple TV.
          case TraversalDirection.up when _hasScrubber:
            _playerFocus.scrubber.requestFocus();
          case TraversalDirection.up when _player.isPlaylist:
            _playerFocus.playlistLine.requestFocus();
          case TraversalDirection.up:
            _playerFocus.back.requestFocus();
          default:
            break;
        }
      case TvSpot.scrubber:
        switch (to) {
          case TraversalDirection.up:
            _playerFocus.playlistLine.requestFocus();
          case TraversalDirection.down:
            _playerFocus.controls[_playerFocus.lastControl].requestFocus();
          default:
            break;
        }
      case TvSpot.playlistLine:
        switch (to) {
          case TraversalDirection.up:
            _playerFocus.back.requestFocus();
          case TraversalDirection.down when _hasScrubber:
            _playerFocus.scrubber.requestFocus();
          case TraversalDirection.down:
            _playerFocus.controls[_playerFocus.lastControl].requestFocus();
          default:
            break;
        }
      case TvSpot.menu:
        _menuArrow(TvMenuRow.values[index], to);
      case TvSpot.favorite || TvSpot.back || TvSpot.settings || TvSpot.restNow:
        _cornerArrow(spot, to);
    }
    return KeyEventResult.handled;
  }

  /// The corner's buttons: Left and Right along them, Down back to play
  /// whichever had the focus; from Settings, into its menu when it is open.
  void _cornerArrow(TvSpot spot, TraversalDirection to) {
    final hasStation = _player.station != null;
    final shown = TvPlayerFocus.cornerShown(hasStation: hasStation);
    final at = shown.indexOf(spot);
    switch (to) {
      case TraversalDirection.left when at > 0:
        _playerFocus.cornerNode(shown[at - 1]).requestFocus();
      case TraversalDirection.right when at >= 0 && at < shown.length - 1:
        _playerFocus.cornerNode(shown[at + 1]).requestFocus();
      case TraversalDirection.down
          when spot == TvSpot.settings && _playerFocus.settingsMenu.isOpen:
        _playerFocus.menu[_menuRows.first]!.requestFocus();
      case TraversalDirection.down when hasStation:
        _focusUnderTopLine();
      default:
        break;
    }
  }

  /// A row of the menu under Settings, as Apple TV's `menuMoved`: Up and
  /// Down along the rows one at a time, Up from the first back to Settings
  /// (the menu stays open), Down from the last to play; Left to "Toate
  /// posturile" and Right to "Ascunde butoanele", the buttons on either
  /// side of Settings, the menu closing as the focus leaves it.
  void _menuArrow(TvMenuRow row, TraversalDirection to) {
    final rows = _menuRows;
    final at = rows.indexOf(row);
    final menu = _playerFocus.menu;
    switch (to) {
      case TraversalDirection.up when at > 0:
        menu[rows[at - 1]]!.requestFocus();
      case TraversalDirection.up:
        _playerFocus.settings.requestFocus();
      case TraversalDirection.down when at >= 0 && at < rows.length - 1:
        menu[rows[at + 1]]!.requestFocus();
      case TraversalDirection.down:
        _focusUnderTopLine();
      case TraversalDirection.left:
        _playerFocus.back.requestFocus();
      case TraversalDirection.right when _player.station != null:
        _playerFocus.restNow.requestFocus();
      default:
        break;
    }
  }

  // MARK: - The corner's menus

  /// The video's subtitles: off, or one of its languages, the one shown
  /// checked (Apple TV's `SubtitlesButton`).
  void _openSubtitlesMenu() {
    final video = _audio.videoService;
    final shown = _player.selectedSubtitle;
    showTvMenu(context, title: 'Subtitrări', items: [
      TvMenuItem(
        label: 'Dezactivate',
        icon: Icons.closed_caption_off_outlined,
        isChecked: !VideoSubtitles.isShown(shown),
        onSelect: () => video.setSubtitles(SubtitleTrack.no()),
      ),
      for (final track in _player.subtitleTracks)
        TvMenuItem(
          label: VideoSubtitles.name(track),
          icon: Icons.closed_caption_rounded,
          isChecked: shown.id == track.id,
          onSelect: () => video.setSubtitles(track),
        ),
    ]);
  }

  /// The sleep timer's row lists its delays, the one set checked.
  void _openSleepMenu() {
    final modes = TvNightModes.instance;
    showTvMenu(context, title: 'Somn', items: [
      for (final minutes in TvNightModes.sleepChoices)
        TvMenuItem(
          label: tvDelayLabel(Duration(minutes: minutes)),
          icon: Icons.schedule_rounded,
          isChecked: modes.sleepMinutes == minutes,
          onSelect: () => modes.setSleep(minutes),
        ),
    ]);
  }

  /// The sleep timer's row's value: "Oprit", or while it runs when it
  /// ends, "până la 23:10".
  static String _sleepDetail(TvNightModes modes) {
    final at = modes.sleepsAt;
    if (at == null) return 'Oprit';
    final time = '${at.hour.toString().padLeft(2, '0')}:'
        '${at.minute.toString().padLeft(2, '0')}';
    return 'până la $time';
  }

  /// Back, as on Apple TV: it ends a move; in the menu under Settings (or
  /// on Settings with its menu open) it closes it, the focus on Settings;
  /// on the station page it goes to
  /// the list; on the list, from a row under the first one, to the top,
  /// and at the top it leaves the app (the station keeps playing). On the
  /// resting screen the press woke it on the station page ([_woke]).
  /// False when Back leaves the app.
  bool handleBack() {
    if (_rest != TvRest.none) return false;
    if (TvActivity.instance.justWoke) return true;
    if (_move != null) {
      _giveUpMove();
      return true;
    }
    final (settings, menu) = _onPage
        ? (_playerFocus.settings, _playerFocus.settingsMenu)
        : (_settingsButton, _listSettingsMenu);
    if (menu.isOpen) {
      settings.requestFocus();
      menu.close();
      return true;
    }
    if (_onPage) {
      _closePage();
      return true;
    }
    if (_pastFirstRow && _shelves.isNotEmpty) {
      _focusRow(0);
      return true;
    }
    return false;
  }

  // MARK: - Build

  TvIdleInputs _idleInputs() {
    final station = _player.station;
    return TvIdleInputs(
      onPlayer: _playerFocus.controls.any((node) => node.hasFocus) ||
          _playerFocus.scrubber.hasFocus ||
          _playerFocus.playlistLine.hasFocus,
      // Playing, starting or just pressed: what the listener wants.
      isPlaying: _player.showsPause,
      isVideo: _player.isVideoMode,
      afterTuneIn: _afterTuneIn,
      onRows: !_onPage,
      nowPlaying: station == null
          ? null
          : TvRestingNowPlaying(
              station: station,
              isPlaying: _player.isPlaying,
              playlistItem: _player.playlistItem,
              heardNow: _player.heardNow,
            ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final chromeHidden = _rest == TvRest.chromeHidden;
    final restsOverFire = _restsOverFire;
    return Stack(
      fit: StackFit.expand,
      children: [
        _Backdrop(
          model: _player,
          showsVideo: _onPage || chromeHidden,
          // Resting over the fire, the list's shade goes with the list.
          onList: !_onPage && !restsOverFire,
          restsOverFire: restsOverFire,
        ),
        _PlayerShade(isShown: _onPage && !chromeHidden && !restsOverFire),
        TvIdleLayer(
          inputs: _idleInputs,
          restNow: _restNow,
          playback: _player,
          onRestChanged: (rest) => setState(() => _rest = rest),
          onFocusGone: _focusSomewhere,
          onWoke: _woke,
          onPlayLast: _playLast,
          child: AnimatedSlide(
            // A resting video keeps only its picture: the chrome slides
            // away (a move, not a fade over the video). So does the
            // playing screen over the fire, which the resting screen lets
            // through.
            offset: chromeHidden || restsOverFire
                ? const Offset(0, 1)
                : Offset.zero,
            duration: const Duration(milliseconds: 500),
            curve: Curves.easeInOutCubic,
            child: _ordered.isEmpty && _player.station == null
                ? const Center(
                    child: CircularProgressIndicator(
                        color: TvColors.primary, strokeWidth: 2.5),
                  )
                : Stack(
                    fit: StackFit.expand,
                    children: [
                      // Under the page, out of the focus's reach: it keeps
                      // its scroll and its rows' focus memory. It fades as
                      // an image: it fills the screen.
                      ExcludeFocus(
                        excluding: _onPage,
                        child: SnapshotFadeTransition(
                          opacity: ReverseAnimation(_pageShown),
                          allowSnapshotting: true,
                          child: _listView(context),
                        ),
                      ),
                      ExcludeFocus(
                        excluding: !_onPage,
                        child: IgnorePointer(
                          ignoring: !_onPage,
                          child: _stationPage(),
                        ),
                      ),
                      // Over both: it stays put as the page comes and goes.
                      _Brand(isShown: _onPage || !_pastFirstRow),
                    ],
                  ),
          ),
        ),
      ],
    );
  }

  Widget _listView(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        CustomScrollView(
          controller: _list,
          physics: const NeverScrollableScrollPhysics(),
          // The rows near the screen stay built, so the focus can go to
          // the row under or over.
          scrollCacheExtent: const ScrollCacheExtent.pixels(600),
          slivers: [
            // The brand's and Settings' room.
            const SliverToBoxAdapter(child: SizedBox(height: _listTop)),
            // Always there, empty with no station: the rows keep their
            // place among the slivers, and their state.
            SliverToBoxAdapter(child: _nowPlaying()),
            SliverList(
              delegate: SliverChildBuilderDelegate(
                (context, row) => _row(row),
                childCount: _shelves.length,
                findChildIndexCallback: (key) {
                  final id = (key as ValueKey<String>).value;
                  final i = _shelves.indexWhere((s) => s.id == id);
                  return i < 0 ? null : i;
                },
              ),
            ),
            if (_display.showsNoFavorites(_shelves.length))
              const SliverToBoxAdapter(child: _NoFavoritesNote()),
            const SliverToBoxAdapter(
                child: SizedBox(height: _roomUnderLastRow)),
          ],
        ),
        _TopFade(isShown: _pastFirstRow),
        _ListHeader(
          isShown: !_pastFirstRow,
          menu: _listSettingsMenu,
          settings: _settingsButton,
          onSettings: _pressListSettings,
          onSettingsArrow: _settingsArrow,
          rowFocus: _listMenu,
          rows: [
            if (TvFireplace.instance.showsButton)
              TvFireplaceMenuRow(
                key: const ValueKey('fireplace'),
                focusNode: _fireplaceRow,
                onArrow: (to) => _listMenuArrow(_fireplaceRow, to),
              ),
            if (TvFireplace.instance.showsButton && _showsFireplaceSound)
              TvFireplaceSoundMenuRow(
                key: const ValueKey('fireplace-sound'),
                focusNode: _fireplaceSoundRow,
                onArrow: (to) => _listMenuArrow(_fireplaceSoundRow, to),
              ),
            if (TvFireplace.instance.showsButton)
              TvCornerMenuRow(
                key: const ValueKey('all-settings'),
                focusNode: _allSettingsRow,
                icon: Icons.settings_outlined,
                title: 'Toate setările',
                onPressed: widget.onOpenSettings,
                onArrow: (to) => _listMenuArrow(_allSettingsRow, to),
              ),
          ],
        ),
      ],
    );
  }

  /// What plays, over the rows, in line with them: the list's first item
  /// (the user: "make sure that the current playing on homescreen is part
  /// of the list and it's scrolled up when i go and focus on items"). It
  /// scrolls up with the rows, fading out as it reaches the brand's line,
  /// as Apple TV's `NowPlayingOverlay`.
  Widget _nowPlaying() {
    if (!_showsNowPlaying) return const SizedBox.shrink();
    return SizedBox(
      height: TvNowPlayingItem.room,
      child: Align(
        alignment: Alignment.topLeft,
        child: Padding(
          // Its edge on the cards' left edge.
          padding: const EdgeInsets.only(left: TvLook.margin),
          child: ListenableBuilder(
            listenable: _list,
            builder: (context, child) =>
                Opacity(opacity: _nowPlayingOpacity, child: child),
            child: TvNowPlayingItem(
              model: _player,
              focusNode: _nowPlayingItem,
              onPressed: _pressNowPlaying,
              onArrow: _nowPlayingArrow,
            ),
          ),
        ),
      ),
    );
  }

  /// Clear at the list's top, gone once it has risen to the brand's line.
  double get _nowPlayingOpacity {
    final scrolled = _list.hasClients ? _list.offset : 0.0;
    const rise = _listTop - TvLook.topBarTop;
    return ((rise - scrolled) / rise).clamp(0.0, 1.0);
  }

  Widget _stationPage() {
    final youtube = _player.youtubeItem;
    return ListenableBuilder(
      listenable: TvNightModes.instance,
      builder: (context, _) => Stack(
        fit: StackFit.expand,
        children: [
          TvPlayerPane(
            model: _player,
            focus: _playerFocus,
            sleepTimerRuns: TvNightModes.instance.sleepTimerRuns,
            sleepDetail: _sleepDetail(TvNightModes.instance),
            showsBody: youtube == null,
            shown: _pageShown,
            actions: TvPlayerActions(
              onArrow: _playerArrow,
              onList: () => showTvPlayerList(context, _player),
              onSubtitles: _openSubtitlesMenu,
              onShare: () {
                final station = _player.station;
                if (station != null) showTvShareSheet(context, station);
              },
              onRestNow: () => _restNow.value++,
              onBack: _closePage,
              onSleep: _openSleepMenu,
              onSettingsButton: _pressPageSettings,
              onSettings: widget.onOpenSettings,
            ),
          ),
          if (youtube != null)
            Padding(
              padding: EdgeInsets.fromLTRB(TvPlayerPane.leading,
                  TvPlayerPane.contentTop, TvLook.margin, 0),
              child: Align(
                alignment: Alignment.topCenter,
                child: FadeTransition(
                  opacity: _pageShown,
                  child: SizedBox(
                    width: TvYoutubeUpNextCard.maxWidth,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      spacing: 14,
                      children: [
                        if (_nextStation case final next?)
                          TvNextStationButton(
                            station: next,
                            focusNode: _nextStationButton,
                            onArrow: (to) =>
                                _youtubeArrow(_nextStationButton, to),
                            onPressed: () => _tuneInNext(next),
                          ),
                        TvYoutubeUpNextCard(
                          // A fresh card per item, so focus starts on its
                          // skip button.
                          key: ValueKey(youtube.id),
                          item: youtube,
                          skipFocusNode: _youtubeSkip,
                          onSkipArrow: (to) => _youtubeArrow(_youtubeSkip, to),
                          countdown: widget.youtubeCountdown,
                          onSkip: () => GetIt.instance<PlaylistController>()
                              .notifyYoutubeItemEnded(itemId: youtube.id),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _row(int row) {
    final shelf = _shelves[row];
    return SizedBox(
      key: ValueKey(shelf.id),
      height: _rowHeight(shelf),
      child: _ShelfRow(
        shelf: shelf,
        scroll: _rowsFocus.row(shelf.id),
        tile: (index) {
          final station = shelf.stations[index];
          final id = station.id as int;
          final moving =
              _move?.stationId == id && shelf.kind == TvShelfKind.favorites;
          return TvStationTile(
            station: station,
            playback: _playbackOf(station),
            isFavorite: _favorites.contains(station.slug),
            focusNode: _rowsFocus.card(shelf.id, id),
            moveSides: moving
                ? (left: index > 0, right: index < shelf.stations.length - 1)
                : null,
            onSelect: () => _press(station, shelf),
            onLongPress: () => _hold(station, shelf),
            onArrow: (to) => _cardArrow(row, index, to),
            onFocused: () => _cardFocused(row, index),
          );
        },
      ),
    );
  }
}

/// The brand in the top left corner, on the list's top and on every
/// station page (the user: "display our logo all the time"): one, over
/// both, so it holds still as the page fades in over the list. It goes
/// once a row under the first holds the focus. A small area, faded on its
/// own.
class _Brand extends StatelessWidget {
  const _Brand({required this.isShown});

  final bool isShown;

  @override
  Widget build(BuildContext context) {
    return Positioned.fill(
      child: IgnorePointer(
        child: TweenAnimationBuilder<double>(
          tween: Tween(end: isShown ? 1 : 0),
          duration: _ListHeader._change,
          builder: (context, a, _) => Stack(
            children: [TvBrandInCorner(opacity: AlwaysStoppedAnimation(a))],
          ),
        ),
      ),
    );
  }
}

/// Settings, in the top right corner on the brand's line, as Apple TV's
/// `HomeListHeader`, with the fireplace and all the settings in the menu
/// a press on it opens (without the fireplace, a press opens all the
/// settings; the sleep timer is the
/// station page's: the user: "on homepage, don't display the sleep
/// button.. only in the station"). Up from what plays (or the first row,
/// with nothing playing) reaches it; once a row under the first holds the
/// focus it fades out, out of the focus's reach, with the brand
/// ([_Brand]). Small areas, faded on their own.
class _ListHeader extends StatelessWidget {
  const _ListHeader({
    required this.isShown,
    required this.menu,
    required this.settings,
    required this.onSettings,
    required this.onSettingsArrow,
    required this.rowFocus,
    required this.rows,
  });

  final bool isShown;
  final TvCornerMenuController menu;
  final FocusNode settings;

  /// A press on Settings: its menu, or all the settings.
  final VoidCallback onSettings;
  final KeyEventResult Function(TraversalDirection to) onSettingsArrow;

  /// The menu's rows and their focus, top to bottom; none: no menu.
  final List<FocusNode> rowFocus;
  final List<Widget> rows;

  static const _change = Duration(milliseconds: 200);

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        Positioned(
          top: TvLook.topBarTop,
          right: TvLook.margin,
          child: ExcludeFocus(
            excluding: !isShown,
            child: AnimatedOpacity(
              opacity: isShown ? 1 : 0,
              duration: _change,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                spacing: TvCornerMenu.gap,
                children: [
                  // Its name hides while the menu hangs under it.
                  ListenableBuilder(
                    listenable: menu,
                    builder: (context, _) => TvCornerButton(
                      focusNode: settings,
                      icon: Icons.settings_outlined,
                      name: 'Setări',
                      showsName: !menu.isOpen || rows.isEmpty,
                      onPressed: onSettings,
                      onArrow: onSettingsArrow,
                    ),
                  ),
                  TvCornerMenu(
                    controller: menu,
                    settings: settings,
                    rowFocus: rowFocus,
                    rows: rows,
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}

/// Along the screen's upper edge once the list has scrolled: the row that
/// leaves the screen there fades out instead of being cut through its
/// captions. Painted colours, never a layer.
class _TopFade extends StatelessWidget {
  const _TopFade({required this.isShown});

  final bool isShown;

  @override
  Widget build(BuildContext context) {
    return Positioned(
      top: 0,
      left: 0,
      right: 0,
      height: 48,
      child: IgnorePointer(
        child: TweenAnimationBuilder<double>(
          tween: Tween(end: isShown ? 1 : 0),
          duration: const Duration(milliseconds: 200),
          builder: (context, a, _) => a == 0
              ? const SizedBox.shrink()
              : DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [
                        Colors.black.withValues(alpha: 0.85 * a),
                        Colors.transparent,
                      ],
                    ),
                  ),
                ),
        ),
      ),
    );
  }
}

/// Behind everything: the video (under its page, or resting alone), else
/// the landscape picture darkened (the station's colours until a picture
/// arrives) or, while the fireplace burns, the fire, and a shade that
/// deepens under the list.
class _Backdrop extends StatelessWidget {
  const _Backdrop({
    required this.model,
    required this.showsVideo,
    required this.onList,
    required this.restsOverFire,
  });

  final TvPlayerModel model;

  /// Only behind the station page or alone: the list stands on the
  /// picture, as Apple TV's.
  final bool showsVideo;
  final bool onList;

  /// The playing screen rests over the fire: it darkens only the corners
  /// with words, so the fire shows.
  final bool restsOverFire;

  @override
  Widget build(BuildContext context) {
    final station = model.station;
    final gallery = TvBackgroundGallery.instance;
    final video = model.isVideoMode && showsVideo;
    return Stack(
      fit: StackFit.expand,
      children: [
        const ColoredBox(color: TvColors.background),
        if (video)
          TvVideoSurface(
              videoService: GetIt.instance<AppAudioHandler>().videoService)
        else
          ListenableBuilder(
            listenable: Listenable.merge([gallery, TvFireplace.instance]),
            builder: (context, _) {
              final picture = gallery.current;
              if (picture == null &&
                  station != null &&
                  !TvFireplace.instance.isShowing) {
                return TvBlurredArtwork(station: station, dim: 0.55);
              }
              // The picture's dim (0x9E); the fire is dark already.
              return TvFireplaceBackdrop(
                pictureUrl: picture?.sized(TvBackgroundGallery.screenPixels),
                fireDim: restsOverFire ? 0 : 0.45,
              );
            },
          ),
        // Painted colours: the shade under the list.
        TweenAnimationBuilder<double>(
          tween: Tween(end: onList ? 0.85 : 0.55),
          duration: const Duration(milliseconds: 350),
          builder: (context, a, _) => DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                stops: const [0, 0.55, 1],
                colors: [
                  Colors.black.withValues(alpha: video ? 0.45 : 0),
                  Colors.black.withValues(alpha: onList ? a * 0.8 : 0),
                  Colors.black.withValues(alpha: video ? a : 0),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}

/// Darker behind the station page and its corner, whatever shows behind
/// them, as Apple TV's `PlayerShade`: a bright picture or video left the
/// song and the buttons hard to read. Painted colours; it goes with the
/// page, and with the chrome when a video rests.
class _PlayerShade extends StatelessWidget {
  const _PlayerShade({required this.isShown});

  final bool isShown;

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      child: TweenAnimationBuilder<double>(
        tween: Tween(end: isShown ? 1 : 0),
        duration: const Duration(milliseconds: 500),
        curve: Curves.easeInOut,
        builder: (context, a, _) => a == 0
            ? const SizedBox.shrink()
            : Stack(
                fit: StackFit.expand,
                children: [
                  DecoratedBox(
                    decoration: BoxDecoration(
                      gradient: RadialGradient(
                        // Apple's 50 % / 40 %, radius 900 of 1080 points.
                        center: const Alignment(0, -0.2),
                        radius: 0.83,
                        colors: [
                          Colors.black.withValues(alpha: 0.45 * a),
                          Colors.transparent,
                        ],
                      ),
                    ),
                  ),
                  DecoratedBox(
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        begin: Alignment.topCenter,
                        end: const Alignment(0, -0.6),
                        colors: [
                          Colors.black.withValues(alpha: 0.35 * a),
                          Colors.transparent,
                        ],
                      ),
                    ),
                  ),
                ],
              ),
      ),
    );
  }
}

/// A row: its title, then its cards side by side.
class _ShelfRow extends StatelessWidget {
  const _ShelfRow({
    required this.shelf,
    required this.scroll,
    required this.tile,
  });

  final TvShelf shelf;
  final ScrollController scroll;
  final Widget Function(int index) tile;

  @override
  Widget build(BuildContext context) {
    const cardsHeight = TvLook.rowFocusRoom +
        TvLook.tileSide +
        TvLook.captionGap +
        TvLook.captionHeight +
        TvLook.rowFocusRoom;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (shelf.showsTitle)
          Padding(
            padding: const EdgeInsets.only(
                left: TvLook.margin, bottom: TvLook.rowTitleGap),
            child: SizedBox(
              height: TvLook.rowTitleHeight,
              child: _ShelfTitle(shelf: shelf),
            ),
          ),
        SizedBox(height: cardsHeight, child: _cards()),
      ],
    );
  }

  Widget _cards() {
    return ListView.builder(
      controller: scroll,
      scrollDirection: Axis.horizontal,
      physics: const NeverScrollableScrollPhysics(),
      // A card in focus grows over the row's edges and the margins.
      clipBehavior: Clip.none,
      padding: const EdgeInsets.fromLTRB(
          TvLook.margin, TvLook.rowFocusRoom, TvLook.margin, 0),
      itemExtent: TvLook.tileSide + TvLook.tileSpacing,
      itemCount: shelf.stations.length,
      itemBuilder: (context, index) => Align(
        // Keyed by station: a favorite being moved keeps its card,
        // and the card its focus.
        key: ValueKey<int>(shelf.stations[index].id as int),
        alignment: Alignment.topLeft,
        child: tile(index),
      ),
      findChildIndexCallback: (key) {
        final id = (key as ValueKey<int>).value;
        final i = shelf.stations.indexWhere((s) => s.id == id);
        return i < 0 ? null : i;
      },
    );
  }
}

class _ShelfTitle extends StatelessWidget {
  const _ShelfTitle({required this.shelf});

  final TvShelf shelf;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        if (shelf.kind == TvShelfKind.favorites) ...[
          const Icon(Icons.favorite_rounded, color: TvColors.primary, size: 16),
          const SizedBox(width: 6),
        ],
        // The phone's icon for the "Pentru tine" order.
        if (shelf.kind == TvShelfKind.forYou) ...[
          const Icon(
            Icons.auto_awesome_rounded,
            color: TvColors.recommended,
            size: 16,
          ),
          const SizedBox(width: 6),
        ],
        Text(
          shelf.title,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 17,
            fontWeight: FontWeight.w700,
          ),
        ),
      ],
    );
  }
}

/// What the home screen says when Settings' "Categorii" shows only
/// "Favorite" and there is none yet: how to add one, as Apple TV's.
class _NoFavoritesNote extends StatelessWidget {
  const _NoFavoritesNote();

  @override
  Widget build(BuildContext context) {
    return const Padding(
      padding: EdgeInsets.fromLTRB(TvLook.margin, 8, TvLook.margin, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Niciun post la Favorite',
              style: TextStyle(
                  color: TvColors.textPrimary,
                  fontSize: 18,
                  fontWeight: FontWeight.w700)),
          SizedBox(height: 6),
          SizedBox(
            width: 560,
            child: Text(
                'Pe postul care cântă apasă „Adaugă la favorite”, sau '
                'alege „Toate” la Setări → Categorii, ține apăsat pe un '
                'post și adaugă-l la favorite.',
                style: TextStyle(
                    color: TvColors.textSecondary, fontSize: 13, height: 1.4)),
          ),
        ],
      ),
    );
  }
}
