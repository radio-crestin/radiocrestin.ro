import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/physics.dart';
import 'package:flutter/rendering.dart' show ScrollCacheExtent;
import 'package:get_it/get_it.dart';

import '../../appAudioHandler.dart';
import '../../queries/getStations.graphql.dart';
import '../../services/home_display.dart';
import '../../services/playlist_controller.dart';
import '../../services/station_data_service.dart';
import '../../types/Station.dart';
import '../../widgets/snapshot_page_transitions.dart';
import '../ambient/tv_activity.dart';
import '../ambient/tv_ambient_settings.dart';
import '../ambient/tv_background_gallery.dart';
import '../ambient/tv_gallery_picture.dart';
import '../ambient/tv_idle_layer.dart';
import '../ambient/tv_resting_screens.dart';
import '../player/tv_lyrics_page.dart';
import '../player/tv_player_list_sheet.dart';
import '../player/tv_player_model.dart';
import '../player/tv_player_pane.dart';
import '../player/tv_player_sheets.dart';
import '../tv_playback_steps.dart';
import '../tv_theme.dart';
import '../tv_youtube_auto_advance.dart';
import '../widgets/tv_blurred_artwork.dart';
import '../widgets/tv_menu.dart';
import '../widgets/tv_video_surface.dart';
import 'tv_home_focus.dart';
import 'tv_home_shelves.dart';
import 'tv_home_text.dart';
import 'tv_station_tile.dart';

/// The Android TV app's one screen, as Apple TV's: the player at the top,
/// the station rows under it.
///
/// The player fills the screen but for the first row ("Favorite"), which
/// peeks at the bottom. Down from the player's buttons scrolls the rows
/// up: a press on a station plays it and keeps the rows open; Up from the
/// first row goes back to the buttons, and the rows sink back to their
/// peek. A video or a TV plays full screen behind the same chrome. After
/// a while without a press everything rests into the picture and the
/// clock ([TvIdleLayer]).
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

  /// 0 while the rows rest low under the player, 1 once the focus came
  /// down to them; a spring, so it may pass 1 a little.
  late final _rowsOpen = AnimationController.unbounded(vsync: this);

  /// Apple TV's `.spring(response: 0.5, dampingFraction: 0.85)`.
  static final _rowsSpring = SpringDescription.withDampingRatio(
    mass: 1,
    stiffness: 157.9, // (2π / 0.5 s)²
    ratio: 0.85,
  );
  final _data = GetIt.instance<StationDataService>();
  final _player = TvPlayerModel();
  final _playerFocus = TvPlayerFocus();
  final _rowsFocus = TvHomeFocus();
  final _page = ScrollController();

  /// How far the rows scrolled over the player from where the page rests
  /// ([_restTop]), 0 to 1, gone once the resting row is in focus
  /// ([TvLook.restingRowsDrop]): the player fades and shrinks with it, and
  /// the resting row's title comes in.
  late final _playerFading = AnimationController(vsync: this);

  /// The row a station was played from, as Apple TV's: it rests under the
  /// player while the player holds the focus, the rows over it out of
  /// sight, and Down from the player goes back to it. Null: the first.
  String? _restingRowId;

  int get _restRow {
    final row = _shelves.indexWhere((s) => s.id == _restingRowId);
    return row < 0 ? 0 : row;
  }

  /// Where the page stands while the player holds the focus: 0, or lower
  /// with a row other than the first resting under the player. Set when
  /// the page is sent there ([_restingOffset]), never sampled after it.
  double _restTop = 0;

  /// A card's tune-in is moving the page itself ([_settleOnPlayer]): the
  /// player shows whole wherever the page stands, and nothing else moves
  /// the page meanwhile.
  bool _settling = false;
  int _settle = 0;

  /// The rows over a lower resting row stand where the player is, though
  /// the page scrolled little from where it rests: while one of them holds
  /// the focus the player is out of sight (1), and it eases back in as the
  /// focus goes up to the player (0).
  late final _coverAbove = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 600))
    ..addListener(_followPage);

  /// The rows over the resting one: out of sight while the player holds
  /// the focus. Faded as images: they are as wide as the screen.
  late final _rowsAboveShown = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 350), value: 1);

  /// The rows, shown; out for a moment after a station is picked
  /// ([_settleOnPlayer]).
  late final _rowsShown = AnimationController(vsync: this, value: 1);
  final _restNow = ValueNotifier<int>(0);
  final List<StreamSubscription<Object?>> _subscriptions = [];

  List<Station> _ordered = const [];
  List<String> _favorites = const [];
  List<String> _hidden = const [];
  HomeDisplay _display = const HomeDisplay();
  List<Query$GetStations$station_groups> _groups = const [];
  List<TvShelf> _shelves = const [];
  _FavoriteMove? _move;

  /// Whether the focus is on the rows: Back then comes up to the player.
  bool _onRows = false;

  /// Until the first key: the page opens on play once there is a station
  /// to show, which may come after the first frame; never on the rows.
  bool _opening = true;
  TvRest _rest = TvRest.none;

  static const _perGridLine = 6;

  @override
  void initState() {
    super.initState();
    _page.addListener(_followPage);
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
        if (node.hasFocus) _playerFocused(control: i);
      });
    }
    for (final node in [
      ..._playerFocus.corner,
      _playerFocus.scrubber,
      _playerFocus.playlistLine,
    ]) {
      node.addListener(() {
        if (node.hasFocus) _playerFocused();
      });
    }
    TvNightModes.instance.addListener(_onNightModes);
    TvBackgroundGallery.instance.forceNight(TvNightModes.instance.isNightTime);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _focusPlay();
      if (_player.station != null) _opening = false;
    });
  }

  void _listen<T>(Stream<T> stream, void Function(T) apply) {
    _subscriptions.add(stream.listen((value) {
      if (!mounted) return;
      setState(() {
        apply(value);
        _rebuildShelves();
      });
      _keepFocusedRowInView();
      _keepRestInPlace();
    }));
  }

  /// Rows that came or went over the resting row move where the page
  /// rests: it follows at once, unseen, with the player in focus.
  void _keepRestInPlace() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || _onRows || _settling || !_page.hasClients) return;
      final rest = _restingOffset;
      if ((rest - _restTop).abs() < 1) return;
      _restTop = rest;
      _page.jumpTo(rest);
    });
  }

  /// The row of the card in focus, kept up when rows come or go (the
  /// first favorite adds "Favorite" over the others).
  String? _focusedRowId;

  void _keepFocusedRowInView() {
    final id = _focusedRowId;
    if (!_onRows || id == null) return;
    final row = _shelves.indexWhere((s) => s.id == id);
    if (row < 0) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _scrollPage(_rowOffset(row));
    });
  }

  void _onPlayer() {
    if (_restsOncePlaying && _player.isPlaying) _restNowPlaying();
    if (_opening && _player.station != null) {
      _opening = false;
      _focusPlayButton();
    }
    _keepControlFocusShown();
    if (mounted) setState(() {});
  }

  /// A song without lyrics empties the lyrics button's place: its focus
  /// goes to the button before it. A radio after a playlist has no
  /// progress bar nor playlist line: their focus goes to play.
  void _keepControlFocusShown() {
    final controls = _playerFocus.controls;
    final shown = _shownControls;
    final onPlaylistParts =
        _playerFocus.scrubber.hasFocus || _playerFocus.playlistLine.hasFocus;
    if (onPlaylistParts && !_player.isPlaylist) {
      controls[TvPlayerFocus.play].requestFocus();
      return;
    }
    if (!controls[TvPlayerFocus.lyrics].hasFocus) return;
    if (shown.contains(TvPlayerFocus.lyrics)) return;
    final before = shown.contains(TvPlayerFocus.dislike)
        ? TvPlayerFocus.dislike
        : TvPlayerFocus.play;
    controls[before].requestFocus();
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
    TvActivity.instance.removeListener(_onActivity);
    widget.linkPlayed.removeListener(_restOncePlaying);
    _linkRest?.cancel();
    _tuneInRest?.cancel();
    _player.removeListener(_onPlayer);
    _player.dispose();
    _playerFocus.dispose();
    _rowsFocus.dispose();
    _page.dispose();
    _playerFading.dispose();
    _rowsAboveShown.dispose();
    _coverAbove.dispose();
    _rowsShown.dispose();
    _restNow.dispose();
    _rowsOpen.dispose();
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

  /// The player's height: at rest only the first row shows under it.
  double _playerHeight(BuildContext context) => TvPlayerPane.height;

  double _rowHeight(TvShelf shelf) => shelf.showsTitle
      ? TvLook.rowHeight
      : TvLook.rowHeight - TvLook.rowTitleHeight - TvLook.rowTitleGap;

  double _rowTop(int index) {
    var top = _playerHeight(context);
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
    // The row it was played from rests under the player from now on.
    final row = _shelves.indexWhere((s) => s.id == shelf.id);
    _restingRowId = row <= 0 ? null : shelf.id;
    final fromFavorites = shelf.kind == TvShelfKind.favorites;
    void tuneIn() => _audio.playStation(station,
        fromFavorites: fromFavorites, fromGroup: shelf.groupSlug);
    final isCurrent = _player.station?.id == station.id;
    // A playing video's card: straight to the video.
    if (isCurrent && _player.isVideoMode && _player.showsPause) {
      _focusPlayButton();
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
    // Up to play, the rows back to their rest; and a while later, with no
    // press, the screen rests too.
    unawaited(_settleOnPlayer());
    _restAfterTuneIn();
  }

  /// How long the rows take to fade out, and the player to fade in.
  static const _crossFade = Duration(milliseconds: 350);

  /// A card tuned a station in, as Apple TV's `settleOnPlayer`: play takes
  /// the focus, the rows fade out as the player fades in whole, the page
  /// jumps to where it rests while unseen, and the rows fade in resting
  /// under it.
  ///
  /// One step after the other, never timers of their own: when the page
  /// scrolled back in sight while the rows came back on a timer, a slow
  /// box showed the rows over the player, both at once.
  Future<void> _settleOnPlayer() async {
    final settle = ++_settle;
    _settling = true;
    _coverAbove.value = 0;
    _rowsShown.animateTo(0, duration: _crossFade, curve: Curves.easeInOut);
    _playerFading.animateTo(0, duration: _crossFade, curve: Curves.easeInOut);
    _focusPlayButton();
    await Future<void>.delayed(_crossFade);
    if (!mounted || settle != _settle) return;
    final playHasFocus = await _playHasTakenFocus();
    if (!mounted || settle != _settle) return;
    if (playHasFocus && _page.hasClients) {
      _restTop = _restingOffset;
      _page.jumpTo(_restTop);
      // The page in its place before the rows show again.
      await Future<void>.delayed(const Duration(milliseconds: 100));
      if (!mounted || settle != _settle) return;
    }
    _endSettling();
  }

  /// Play holds the focus, a moment after it was asked to; up to 500 ms.
  Future<bool> _playHasTakenFocus() async {
    final play = _playerFocus.controls[TvPlayerFocus.play];
    for (var i = 0; i < 10 && !play.hasFocus; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 50));
    }
    return play.hasFocus;
  }

  /// The rows come back where they rest, and the player follows the page
  /// again. Also when the focus went down to the rows before the end.
  void _endSettling() {
    if (!_settling) return;
    _settle++;
    _settling = false;
    _followPage();
    _rowsShown.animateTo(1,
        duration: const Duration(milliseconds: 400), curve: Curves.easeIn);
  }

  /// Opened from the TV's home screen to listen or watch: the playing
  /// screen (the video alone, or the radio's) once it plays, as Apple
  /// TV's Top Shelf; not if it hasn't started within half a minute.
  bool _restsOncePlaying = false;
  Timer? _linkRest;

  /// The link is being tuned in: from 400 ms on (a station playing before
  /// has stopped by then, as Apple TV waits) the first moment it plays.
  void _restOncePlaying() {
    _focusPlayButton();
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

  /// After a tune-in from a card, how long without a press before the
  /// screen rests, as on Apple TV.
  static const _tuneInRestDelay = Duration(seconds: 8);
  Timer? _tuneInRest;

  void _restAfterTuneIn() {
    _tuneInRest?.cancel();
    _tuneInRest = Timer(_tuneInRestDelay, () {
      if (!mounted || _rest != TvRest.none) return;
      // Not over a sheet or a menu opened since.
      if (ModalRoute.of(context)?.isCurrent != true) return;
      _restNow.value++;
    });
  }

  /// Any press keeps the screen awake after a tune-in; a key ends the
  /// opening's wait for a station ([_opening]).
  void _onActivity() {
    _tuneInRest?.cancel();
    if (TvActivity.instance.lastKey != null) _opening = false;
  }

  /// Up from the first row: play, which stands far over it, faded
  /// behind the page (the corner's settings with no station).
  void _focusPlayFromRows() =>
      _player.station == null ? _focusPlay() : _focusPlayButton();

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

  void _focusPlay() {
    if (!mounted) return;
    final node = _player.station == null
        ? _playerFocus.corner[TvPlayerFocus.settings]
        : _playerFocus.controls[_playerFocus.lastControl];
    node.requestFocus();
  }

  /// The player took the focus: the rows sink back to their peek, the
  /// resting row's top half under the player.
  void _playerFocused({int? control}) {
    if (control != null) _playerFocus.lastControl = control;
    _setOnRows(false);
    // A tune-in moves the page itself ([_settleOnPlayer]).
    if (_settling || !_page.hasClients) return;
    // Where it rests, set first: the player fades in as the page comes.
    _restTop = _restingOffset;
    _coverAbove.animateTo(0, curve: Curves.easeInOut);
    _followPage();
    _scrollPage(_restTop, toRest: true);
  }

  /// [_restOffset] within the page's reach.
  double get _restingOffset =>
      _restOffset.clamp(0.0, _page.position.maxScrollExtent);

  /// The page's scroll with [_restRow] resting under the player: its cards
  /// where the first row's stand at rest.
  double get _restOffset {
    final row = _restRow;
    if (row == 0 || _shelves.isEmpty) return 0;
    return _rowTop(row) +
        _cardsInset(_shelves[row]) -
        _playerHeight(context) -
        _cardsInset(_shelves.first);
  }

  /// The focus came down to the rows, or went back up: the rows spring up
  /// into view or sink back to their peek, and the player fades with them.
  void _setOnRows(bool onRows) {
    if (onRows == _onRows) return;
    setState(() => _onRows = onRows);
    onRows ? _rowsAboveShown.forward() : _rowsAboveShown.reverse();
    _rowsOpen.animateWith(SpringSimulation(
      _rowsSpring,
      _rowsOpen.value,
      onRows ? 1 : 0,
      _rowsOpen.velocity,
    ));
  }

  void _focusRow(int row, {double? fromX}) {
    final shelf = _shelves[row];
    final index =
        _rowsFocus.remembered[shelf.id] ?? _nearestCard(shelf, fromX) ?? 0;
    final clamped = index.clamp(0, shelf.stations.length - 1);
    _scrollPage(_rowOffset(row));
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

  /// The page's scroll that shows [row], open ([_RowsMotion]), as Apple
  /// TV's: every focused row's cards stand where the first row's do once
  /// the page scrolled up [TvLook.restingRowsDrop] from its top. The player
  /// and the corner stay behind, fading as the rows scroll over them
  /// ([_playerFading]).
  double _rowOffset(int row) =>
      _openCardsTop(row) -
      _focusedCardsTop +
      (row == _shelves.length - 1 ? _roomUnderLastRow : 0);

  /// The last grid line stands higher, with room under it, so the page
  /// shows it ends (Apple TV's 80 points, halved).
  static const _roomUnderLastRow = 40.0;

  /// Where a focused row's cards stand on the screen: a little higher than
  /// Apple TV's, so the enlarged card's second caption line stays whole.
  double get _focusedCardsTop =>
      _playerHeight(context) +
      _cardsInset(_shelves.first) -
      TvLook.restingRowsDrop -
      _captionRoom;

  static const _captionRoom = 8.0;

  /// From a row's top to its cards': its title, then the room the card in
  /// focus grows into.
  static double _cardsInset(TvShelf shelf) =>
      (shelf.showsTitle ? TvLook.rowTitleHeight + TvLook.rowTitleGap : 0) +
      TvLook.rowFocusRoom;

  /// Where [row]'s cards stand on the page once the rows are open: they
  /// grow from the first row's top, so each lower row moves down with the
  /// growth above it.
  double _openCardsTop(int row) {
    final first = _playerHeight(context);
    final cardsTop = _rowTop(row) + _cardsInset(_shelves[row]);
    return first + (cardsTop - first) * TvLook.openRowsScale;
  }

  void _scrollPage(double offset, {bool toRest = false}) {
    if (!_page.hasClients) return;
    final target = offset.clamp(0.0, _page.position.maxScrollExtent);
    if ((target - _page.offset).abs() < 1) return;
    // Back to where the page rests slowly enough that the player fades in
    // behind as it comes, as Apple TV's.
    _page.animateTo(target,
        duration: Duration(milliseconds: toRest ? 600 : 350),
        curve: toRest ? Curves.easeInOut : Curves.easeOutCubic);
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
    // Down again before a tune-in settled: the rows come back at once.
    _endSettling();
    // Over the resting row: the player stays out of sight (it is already,
    // the focus came up through the resting row).
    if (row < _restRow) _coverAbove.value = 1;
    final shelf = _shelves[row];
    _rowsFocus.remembered[shelf.id] = index;
    _focusedRowId = shelf.id;
    _scrollPage(_rowOffset(row));
    _scrollRowTo(shelf.id, index);
    _setOnRows(true);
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
        row > 0 ? _focusRow(row - 1, fromX: x) : _focusPlayFromRows();
      case TraversalDirection.down:
        if (_move != null) break;
        if (row + 1 < _shelves.length) _focusRow(row + 1, fromX: x);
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
      if (canRate && _player.hasLyrics) TvPlayerFocus.lyrics,
    ];
  }

  /// The playing item of a playlist has a length to move through.
  bool get _hasScrubber => _player.isPlaylist && TvPlaybackSteps.canSeek;

  KeyEventResult _playerArrow(TvSpot spot, int index, TraversalDirection to) {
    final corner = _playerFocus.corner;
    final hasStation = _player.station != null;
    final first = hasStation ? TvPlayerFocus.list : TvPlayerFocus.settings;
    // Down: the row resting under the player, the first unless a station
    // was played from another.
    void rows() {
      if (_shelves.isNotEmpty) _focusRow(_restRow);
    }

    switch (spot) {
      case TvSpot.control:
        final shown = _shownControls;
        final at = shown.indexOf(index);
        switch (to) {
          case TraversalDirection.left when at > 0:
            _playerFocus.controls[shown[at - 1]].requestFocus();
          case TraversalDirection.right when at < shown.length - 1:
            _playerFocus.controls[shown[at + 1]].requestFocus();
          // Right past the last button: up to the corner's first button,
          // "Melodii recente", as on Apple TV.
          case TraversalDirection.right:
            corner[first].requestFocus();
          // Up: a playlist item's progress bar, else the playlist's line;
          // never the corner.
          case TraversalDirection.up when _hasScrubber:
            _playerFocus.scrubber.requestFocus();
          case TraversalDirection.up when _player.isPlaylist:
            _playerFocus.playlistLine.requestFocus();
          case TraversalDirection.down:
            rows();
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
          case TraversalDirection.down when _hasScrubber:
            _playerFocus.scrubber.requestFocus();
          case TraversalDirection.down:
            _playerFocus.controls[_playerFocus.lastControl].requestFocus();
          default:
            break;
        }
      case TvSpot.corner:
        switch (to) {
          case TraversalDirection.left when index > first:
            corner[index - 1].requestFocus();
          case TraversalDirection.right when index < TvPlayerFocus.settings:
            corner[index + 1].requestFocus();
          // Down: back to play, whichever button had the focus before.
          case TraversalDirection.down:
            hasStation
                ? _playerFocus.controls[TvPlayerFocus.play].requestFocus()
                : rows();
          default:
            break;
        }
    }
    return KeyEventResult.handled;
  }

  // MARK: - The corner's menus

  /// Settings opens a menu first, as on Apple TV: the sleep timer at hand,
  /// all the settings after it.
  void _openSettingsMenu() {
    final modes = TvNightModes.instance;
    showTvMenu(context, title: 'Setări', items: [
      TvMenuItem(
        label: _sleepTitle(modes),
        icon: Icons.bedtime_outlined,
        onSelect: _openSleepMenu,
      ),
      TvMenuItem(
        label: 'Toate setările',
        icon: Icons.settings_rounded,
        onSelect: widget.onOpenSettings,
      ),
      // Closes the menu, as Back does: Apple TV's menu ends with it.
      TvMenuItem(
        label: 'Înapoi',
        icon: Icons.chevron_left_rounded,
        onSelect: () {},
      ),
    ]);
  }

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

  static String _sleepTitle(TvNightModes modes) {
    final at = modes.sleepsAt;
    if (at == null) return 'Somn';
    final time = '${at.hour.toString().padLeft(2, '0')}:'
        '${at.minute.toString().padLeft(2, '0')}';
    return 'Somn · până la $time';
  }

  /// Back, as on Apple TV: on the resting screen (or a video alone) it
  /// leaves the app; it ends a move; while something plays it rests the
  /// screen at once, the focus kept for the next press; with nothing
  /// playing it brings the rows back to the player. False when Back
  /// leaves the app.
  bool handleBack() {
    if (_rest != TvRest.none) return false;
    if (TvActivity.instance.justWoke) return true;
    if (_move != null) {
      _giveUpMove();
      return true;
    }
    if (_player.showsPause) {
      _restNow.value++;
      return true;
    }
    if (_onRows) {
      _focusPlay();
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
      onRows: _onRows,
      nowPlaying: station == null
          ? null
          : TvRestingNowPlaying(
              station: station,
              isPlaying: _player.isPlaying,
              playlistItem: _player.playlistItem,
            ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final chromeHidden = _rest == TvRest.chromeHidden;
    return Stack(
      fit: StackFit.expand,
      children: [
        _Backdrop(model: _player, rowsOpen: _onRows),
        _PlayerShade(isShown: !chromeHidden),
        TvIdleLayer(
          inputs: _idleInputs,
          restNow: _restNow,
          playback: _player,
          onRestChanged: (rest) => setState(() => _rest = rest),
          onFocusGone: _focusPlay,
          child: AnimatedSlide(
            // A resting video keeps only its picture: the chrome slides
            // away (a move, not a fade over the video).
            offset: chromeHidden ? const Offset(0, 1) : Offset.zero,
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
                      _fixedPlayer(context),
                      // The rows fade as an image: they fill the screen.
                      SnapshotFadeTransition(
                        opacity: _rowsShown,
                        allowSnapshotting: true,
                        child: _pageView(context),
                      ),
                    ],
                  ),
          ),
        ),
      ],
    );
  }

  Widget _pageView(BuildContext context) {
    return CustomScrollView(
      controller: _page,
      physics: const NeverScrollableScrollPhysics(),
      // The rows near the screen stay built, so the focus can go to the
      // row under or over.
      scrollCacheExtent: const ScrollCacheExtent.pixels(600),
      slivers: [
        // The player's room: the player stays behind, the rows scroll up
        // over it.
        SliverToBoxAdapter(child: SizedBox(height: _playerHeight(context))),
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
        SliverToBoxAdapter(
            child: SizedBox(height: MediaQuery.sizeOf(context).height / 2)),
      ],
    );
  }

  /// The player fades as the page scrolls away from where it rests, and
  /// stays out of sight under the rows over a lower resting row
  /// ([_coverAbove]). Whole while a tune-in settles ([_settleOnPlayer]).
  void _followPage() {
    if (_settling || !_page.hasClients) return;
    final scrolled = (_page.offset - _restTop).abs() / TvLook.restingRowsDrop;
    final cover = _coverAbove.value;
    _playerFading.value = scrolled > cover ? scrolled : cover;
  }

  /// The player, fixed at the top behind the page.
  Widget _fixedPlayer(BuildContext context) {
    return Positioned(
      top: 0,
      left: 0,
      right: 0,
      height: _playerHeight(context),
      child: ListenableBuilder(
        listenable: TvNightModes.instance,
        builder: (context, _) => _playerPane(),
      ),
    );
  }

  Widget _playerPane() {
    final youtube = _player.youtubeItem;
    return Stack(
      fit: StackFit.expand,
      children: [
        TvPlayerPane(
          model: _player,
          focus: _playerFocus,
          sleepTimerRuns: TvNightModes.instance.sleepTimerRuns,
          showsBody: youtube == null,
          fading: _playerFading,
          actions: TvPlayerActions(
            onArrow: _playerArrow,
            onList: () => showTvPlayerList(context, _player),
            onLyrics: () => showTvLyrics(context, _player),
            onShare: () {
              final station = _player.station;
              if (station != null) showTvShareSheet(context, station);
            },
            onRestNow: () => _restNow.value++,
            onSettings: _openSettingsMenu,
          ),
        ),
        if (youtube != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(TvPlayerPane.leading,
                TvPlayerPane.contentTop, TvLook.margin, 0),
            child: Align(
              alignment: Alignment.topLeft,
              child: FadeTransition(
                opacity: ReverseAnimation(_playerFading),
                child: TvYoutubeUpNextCard(
                  // A fresh card per item, so focus starts on its skip
                  // button.
                  key: ValueKey(youtube.id),
                  item: youtube,
                  countdown: widget.youtubeCountdown,
                  onSkip: () => GetIt.instance<PlaylistController>()
                      .notifyYoutubeItemEnded(itemId: youtube.id),
                ),
              ),
            ),
          ),
      ],
    );
  }

  Widget _row(int row) {
    final shelf = _shelves[row];
    final content = _rowContent(row, shelf);
    return _RowsMotion(
      key: ValueKey(shelf.id),
      open: _rowsOpen,
      top: _rowTop(row) - _playerHeight(context),
      // Over the resting row: out of sight under the player. Every row in
      // the same wrapper, so a row moving over or under keeps its cards
      // (and their focus).
      child: SnapshotFadeTransition(
        opacity: row < _restRow ? _rowsAboveShown : kAlwaysCompleteAnimation,
        allowSnapshotting: true,
        child: content,
      ),
    );
  }

  Widget _rowContent(int row, TvShelf shelf) {
    return SizedBox(
      height: _rowHeight(shelf),
      child: _ShelfRow(
        shelf: shelf,
        revealsTitleWith: row == _restRow ? _playerFading : null,
        isQuiet: !_onRows,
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
            isQuiet: !_onRows,
          );
        },
      ),
    );
  }
}

/// A row of the page, grown with the others as Apple TV's rows grow: the
/// focus coming down to them makes them a little larger
/// ([TvLook.openRowsScale], all the rows together, from their top left),
/// while the page scrolls them up into view ([TvMainScreenState
/// ._rowOffset]). A transform, so nothing is laid out again.
class _RowsMotion extends StatelessWidget {
  const _RowsMotion({
    super.key,
    required this.open,
    required this.top,
    required this.child,
  });

  /// 0 at rest, 1 open ([TvMainScreenState._rowsOpen]).
  final Animation<double> open;

  /// This row's top under the first row's: the rows grow as one, so a
  /// row lower down moves down with the growth above it.
  final double top;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: open,
      child: child,
      builder: (context, child) {
        final t = open.value;
        final scale = 1 + (TvLook.openRowsScale - 1) * t;
        final dy = top * (scale - 1);
        return Transform(
          alignment: Alignment.topLeft,
          transform: Matrix4.translationValues(0, dy, 0)
            ..scaleByDouble(scale, scale, 1, 1),
          child: child,
        );
      },
    );
  }
}

/// Behind everything: the video, or the landscape picture darkened (the
/// station's colours until a picture arrives), and a shade that deepens
/// under the rows.
class _Backdrop extends StatelessWidget {
  const _Backdrop({required this.model, required this.rowsOpen});

  final TvPlayerModel model;
  final bool rowsOpen;

  @override
  Widget build(BuildContext context) {
    final station = model.station;
    final gallery = TvBackgroundGallery.instance;
    return Stack(
      fit: StackFit.expand,
      children: [
        const ColoredBox(color: TvColors.background),
        if (model.isVideoMode)
          TvVideoSurface(
              videoService: GetIt.instance<AppAudioHandler>().videoService)
        else
          ListenableBuilder(
            listenable: gallery,
            builder: (context, _) {
              final picture = gallery.current;
              if (picture == null && station != null) {
                return TvBlurredArtwork(station: station, dim: 0.55);
              }
              return Stack(
                fit: StackFit.expand,
                children: [
                  TvGalleryPicture(url: picture?.sized(1920)),
                  const ColoredBox(color: Color(0x9E000000)),
                ],
              );
            },
          ),
        // Painted colours: the shade under the rows deepens as they open.
        TweenAnimationBuilder<double>(
          tween: Tween(end: rowsOpen ? 0.85 : 0.55),
          duration: const Duration(milliseconds: 350),
          builder: (context, a, _) => DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                stops: const [0, 0.55, 1],
                colors: [
                  Colors.black.withValues(alpha: model.isVideoMode ? 0.45 : 0),
                  Colors.black.withValues(alpha: rowsOpen ? a * 0.8 : 0),
                  Colors.black.withValues(alpha: a),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}

/// Darker behind the player and the corner, whatever shows behind them, as
/// Apple TV's `PlayerShade`: a bright picture or video left the song and
/// the buttons hard to read. Painted colours; it goes with the chrome when
/// a video rests.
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
    this.revealsTitleWith,
    required this.isQuiet,
    required this.scroll,
    required this.tile,
  });

  final TvShelf shelf;

  /// How far the page scrolled to the first row, which brings its title
  /// in: out of sight while the rows rest under the player. Null: always
  /// shown.
  final Animation<double>? revealsTitleWith;

  /// While the player holds the focus the rows keep out of the eye, as
  /// Apple TV's at 60 %: the title fades (a small area), the cards dim
  /// themselves ([TvStationTile.isQuiet]).
  final bool isQuiet;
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
              child: _RevealsWithPage(
                shown: revealsTitleWith,
                child: AnimatedOpacity(
                  opacity: isQuiet ? TvLook.quietRows : 1,
                  duration: _quietChange,
                  curve: Curves.easeInOut,
                  child: _ShelfTitle(shelf: shelf),
                ),
              ),
            ),
          ),
        SizedBox(height: cardsHeight, child: _cards()),
      ],
    );
  }

  static const _quietChange = Duration(milliseconds: 350);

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

/// Comes in as the page scrolls to the first row, faded and 8 dp lower
/// until then (Apple TV's 16 points, halved). A title: a small layer.
class _RevealsWithPage extends StatelessWidget {
  const _RevealsWithPage({required this.shown, required this.child});

  /// Null: always shown.
  final Animation<double>? shown;
  final Widget child;

  static const _rise = 8.0;

  @override
  Widget build(BuildContext context) {
    final shown = this.shown;
    if (shown == null) return child;
    return AnimatedBuilder(
      animation: shown,
      builder: (context, child) => Transform.translate(
        offset: Offset(0, _rise * (1 - shown.value)),
        child: child,
      ),
      child: FadeTransition(opacity: shown, child: child),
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
