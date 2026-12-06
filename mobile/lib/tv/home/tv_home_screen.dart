import 'dart:async';

import 'package:audio_service/audio_service.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show ScrollCacheExtent;
import 'package:get_it/get_it.dart';

import '../../appAudioHandler.dart';
import '../../queries/getStations.graphql.dart';
import '../../services/station_data_service.dart';
import '../../types/Station.dart';
import '../tv_theme.dart';
import '../widgets/tv_menu.dart';
import 'tv_home_focus.dart';
import 'tv_home_hero.dart';
import 'tv_home_shelves.dart';
import 'tv_home_text.dart';
import 'tv_station_tile.dart';

/// The Android TV home screen, laid out as Apple TV's (`HomeView.swift`).
///
/// A hero for the station that plays (or was played last) with its
/// buttons; the full player and Settings in the top right corner; then
/// rows of station cards by category, "Favorite" first, and the stations
/// without a category in a closing grid. A press plays a radio where the
/// listener is; a press on the one that plays opens the player, as does a
/// TV or a playlist station at once. Holding a card (or the remote's Menu
/// key) opens its menu: the favorite, and in "Favorite" moving it.
///
/// The focus moves by rows: up and down land on the card last in focus in
/// the row ([TvHomeFocus]), and the page scrolls so the row in focus
/// stands near the top. Back from a lower row comes back to the hero.
class TvHomeScreen extends StatefulWidget {
  const TvHomeScreen({
    super.key,
    required this.onOpenPlayer,
    required this.onOpenSettings,
    this.initialFocusKey,
    this.onFocusKey,
  });

  final VoidCallback onOpenPlayer;
  final VoidCallback onOpenSettings;

  /// Where the focus lands on mount: the place the listener left.
  final String? initialFocusKey;

  /// Reports where the focus is, for [initialFocusKey] next time.
  final ValueChanged<String>? onFocusKey;

  @override
  State<TvHomeScreen> createState() => TvHomeScreenState();
}

/// The favorite being moved, and the order to go back to on Back.
typedef _FavoriteMove = ({int stationId, List<String> original});

class TvHomeScreenState extends State<TvHomeScreen> {
  final _audio = GetIt.instance<AppAudioHandler>();
  final _data = GetIt.instance<StationDataService>();
  final _focus = TvHomeFocus();
  final _page = ScrollController();
  final List<StreamSubscription<Object?>> _subscriptions = [];

  Station? _current;
  Station? _heardLast;
  List<Station> _ordered = const [];
  List<String> _favorites = const [];
  List<String> _hidden = const [];
  List<Query$GetStations$station_groups> _groups = const [];
  bool _playing = false;
  bool _loading = false;

  List<TvShelf> _shelves = const [];
  _FavoriteMove? _move;

  /// Whether the focus is below the first row: Back then comes up.
  bool _pastFirstRow = false;

  static const _perGridLine = 7;

  @override
  void initState() {
    super.initState();
    _current = _audio.currentStation.valueOrNull;
    _ordered = _data.orderedStations.value;
    _favorites = _data.favoriteStationSlugs.value;
    _hidden = _data.hiddenStationSlugs.value;
    _groups = _data.stationGroups.value;
    _readPlayback(_audio.playbackState.value);
    _rebuildShelves();
    _listen(_audio.currentStation.stream, (s) => _current = s);
    _listen(_data.orderedStations.stream, (s) => _ordered = s);
    _listen(_data.favoriteStationSlugs.stream, (s) => _favorites = s);
    _listen(_data.hiddenStationSlugs.stream, (s) => _hidden = s);
    _listen(_data.stationGroups.stream, (s) => _groups = s);
    _subscriptions.add(_audio.playbackState.stream.listen((state) {
      final before = (_playing, _loading);
      _readPlayback(state);
      if (mounted && before != (_playing, _loading)) setState(() {});
    }));
    _audio.getLastPlayedStation().then((station) {
      if (mounted) setState(() => _heardLast = station);
    });
    WidgetsBinding.instance.addPostFrameCallback((_) => _restoreFocus());
  }

  void _listen<T>(Stream<T> stream, void Function(T) apply) {
    _subscriptions.add(stream.listen((value) {
      if (!mounted) return;
      setState(() {
        apply(value);
        _rebuildShelves();
      });
    }));
  }

  void _readPlayback(PlaybackState state) {
    _playing = state.playing;
    _loading = state.processingState == AudioProcessingState.loading ||
        state.processingState == AudioProcessingState.buffering;
  }

  @override
  void dispose() {
    for (final s in _subscriptions) {
      s.cancel();
    }
    _page.dispose();
    _focus.dispose();
    super.dispose();
  }

  // MARK: - Rows

  void _rebuildShelves() {
    final hidden = _hidden.toSet();
    final all = [
      for (final s in _ordered)
        if (!hidden.contains(s.slug)) s,
    ];
    final favorites = _data.favoritesIn(all);
    _shelves = TvHomeShelves.build(
      all: all,
      favorites: favorites,
      groups: _groups,
      perGridLine: _perGridLine,
    ).where((shelf) => shelf.stations.isNotEmpty).toList();
    _focus.keepOnly(
      cards: {
        for (final shelf in _shelves)
          for (final s in shelf.stations)
            TvHomeFocus.cardKey(shelf.id, s.id as int),
      },
      rows: {for (final shelf in _shelves) shelf.id},
    );
  }

  double _rowHeight(TvShelf shelf) => shelf.showsTitle
      ? TvLook.rowHeight
      : TvLook.rowHeight - TvLook.rowTitleHeight - TvLook.rowTitleGap;

  double _rowTop(int index) {
    var top = TvLook.heroHeight;
    for (var i = 0; i < index; i++) {
      top += _rowHeight(_shelves[i]);
    }
    return top;
  }

  // MARK: - Hero

  ({Station station, TvHeroReason reason})? get _hero {
    final current = _current;
    if (current != null) return (station: current, reason: TvHeroReason.current);
    final last = _heardLast;
    if (last != null) return (station: last, reason: TvHeroReason.heardLast);
    final first = _shelves.isEmpty ? null : _shelves.first.stations.first;
    return first == null ? null : (station: first, reason: TvHeroReason.first);
  }

  TvPlayback _playbackOf(Station station) {
    if (_current?.id != station.id) return TvPlayback.notCurrent;
    return _playing || _loading ? TvPlayback.playing : TvPlayback.paused;
  }

  void _heroPlayPause() {
    final station = _hero?.station;
    if (station == null) return;
    if (station.isTv || station.isPlaylist) {
      if (_current?.id != station.id) _audio.playStation(station);
      widget.onOpenPlayer();
      return;
    }
    switch (_playbackOf(station)) {
      case TvPlayback.notCurrent:
        _audio.playStation(station);
      case TvPlayback.playing:
        _audio.pause();
      case TvPlayback.paused:
        _audio.play();
    }
  }

  void _heroSkip(int by) {
    final station = _hero?.station;
    if (station == null) return;
    if (_current?.id == station.id) {
      by > 0 ? _audio.skipToNext() : _audio.skipToPrevious();
      return;
    }
    final String slug = station.slug;
    final other = by > 0
        ? _data.getNextStation(slug)
        : _data.getPreviousStation(slug);
    if (other != null) _audio.playStation(other);
  }

  void _openPlayer() {
    final station = _hero?.station;
    if (_current == null && station != null) _audio.selectStation(station);
    widget.onOpenPlayer();
  }

  // MARK: - Pressing and holding a card

  void _press(Station station, TvShelf shelf) {
    if (_move != null) {
      _endMove();
      return;
    }
    final fromFavorites = shelf.kind == TvShelfKind.favorites;
    switch (TvStationPress.of(station, _playbackOf(station))) {
      case TvStationPress.tuneIn:
        _audio.playStation(station,
            fromFavorites: fromFavorites, fromGroup: shelf.groupSlug);
      case TvStationPress.resume:
        _audio.play();
      case TvStationPress.openPlayer:
        if (_current?.id != station.id) {
          _audio.playStation(station,
              fromFavorites: fromFavorites, fromGroup: shelf.groupSlug);
        }
        widget.onOpenPlayer();
    }
  }

  void _hold(Station station, TvShelf shelf) {
    if (_move != null) {
      showTvMenu(context, title: station.title as String, items: [
        TvMenuItem(
            label: 'Lasă aici',
            icon: Icons.check_rounded,
            onSelect: _endMove),
        TvMenuItem(
            label: 'Pune înapoi',
            icon: Icons.undo_rounded,
            onSelect: _giveUpMove),
      ]);
      return;
    }
    final isFavorite = _favorites.contains(station.slug);
    final inFavorites = shelf.kind == TvShelfKind.favorites;
    showTvMenu(context, title: station.title as String, items: [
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

  // MARK: - Moving a favorite

  void _beginMove(Station station) {
    setState(() => _move = (
          stationId: station.id as int,
          original: List.of(_favorites),
        ));
  }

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

  void _restoreFocus() {
    if (!mounted) return;
    final key = widget.initialFocusKey;
    if (key != null && _focusByKey(key)) return;
    if (_shelves.isNotEmpty) {
      _focusRow(0, jump: true);
    } else {
      _focus.settings.requestFocus();
    }
  }

  bool _focusByKey(String key) {
    if (key == 'hero-play' && _hero != null) {
      _focus.play.requestFocus();
      return true;
    }
    for (final (row, shelf) in _shelves.indexed) {
      final index = shelf.stations.indexWhere(
          (s) => TvHomeFocus.cardKey(shelf.id, s.id as int) == key);
      if (index < 0) continue;
      _focus.remembered[shelf.id] = index;
      _focusRow(row, jump: true);
      return true;
    }
    return false;
  }

  /// Focuses the card row [row] remembers, or the one under [fromX].
  void _focusRow(int row, {double? fromX, bool jump = false}) {
    final shelf = _shelves[row];
    final index = _focus.remembered[shelf.id] ??
        _nearestCard(shelf, fromX) ??
        0;
    final clamped = index.clamp(0, shelf.stations.length - 1);
    _scrollPageTo(row, jump: jump);
    _scrollRowTo(shelf.id, clamped, jump: jump);
    _focus.card(shelf.id, shelf.stations[clamped].id as int).requestFocus();
  }

  int? _nearestCard(TvShelf shelf, double? x) {
    if (x == null) return null;
    int? best;
    var bestDistance = double.infinity;
    for (final (i, s) in shelf.stations.indexed) {
      final node = _focus.card(shelf.id, s.id as int);
      if (node.context == null) continue;
      final distance = (node.rect.center.dx - x).abs();
      if (distance < bestDistance) {
        bestDistance = distance;
        best = i;
      }
    }
    return best;
  }

  void _scrollPageTo(int row, {bool jump = false}) {
    if (!_page.hasClients) return;
    final target = row == 0
        ? 0.0
        : (_rowTop(row) - 24).clamp(0.0, _page.position.maxScrollExtent);
    if (jump) {
      _page.jumpTo(target);
    } else {
      _page.animateTo(target,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOutCubic);
    }
  }

  void _scrollRowTo(String rowId, int index, {bool jump = false}) {
    final scroll = _focus.row(rowId);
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
    if (jump) {
      scroll.jumpTo(target);
    } else {
      scroll.animateTo(target,
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOutCubic);
    }
  }

  void _cardFocused(int row, int index) {
    final shelf = _shelves[row];
    _focus.remembered[shelf.id] = index;
    _scrollPageTo(row);
    _scrollRowTo(shelf.id, index);
    _setPastFirstRow(row > 0);
    widget.onFocusKey?.call(
        TvHomeFocus.cardKey(shelf.id, shelf.stations[index].id as int));
  }

  void _setPastFirstRow(bool past) {
    if (past != _pastFirstRow) setState(() => _pastFirstRow = past);
  }

  KeyEventResult _cardArrow(int row, int index, TraversalDirection to) {
    final shelf = _shelves[row];
    final x = _focus.card(shelf.id, shelf.stations[index].id as int)
        .rect
        .center
        .dx;
    switch (to) {
      case TraversalDirection.left || TraversalDirection.right:
        final step = to == TraversalDirection.left ? -1 : 1;
        final target = index + step;
        if (_move != null) {
          _carry(shelf.stations[index], to: target);
        } else if (target >= 0 && target < shelf.stations.length) {
          _focus.card(shelf.id, shelf.stations[target].id as int)
              .requestFocus();
        }
      case TraversalDirection.up:
        if (_move != null) break;
        if (row > 0) {
          _focusRow(row - 1, fromX: x);
        } else {
          _focusHero();
        }
      case TraversalDirection.down:
        if (_move != null) break;
        if (row + 1 < _shelves.length) _focusRow(row + 1, fromX: x);
    }
    return KeyEventResult.handled;
  }

  void _focusHero() {
    _scrollPageTo(0);
    _setPastFirstRow(false);
    (_hero != null ? _focus.play : _focus.settings).requestFocus();
  }

  KeyEventResult _heroArrow(TvHeroControl from, TraversalDirection to) {
    final hasHero = _hero != null;
    FocusNode? target = switch ((from, to)) {
      (TvHeroControl.previous, TraversalDirection.right) => _focus.play,
      (TvHeroControl.play, TraversalDirection.left) => _focus.previous,
      (TvHeroControl.play, TraversalDirection.right) => _focus.next,
      (TvHeroControl.next, TraversalDirection.left) => _focus.play,
      (TvHeroControl.next, TraversalDirection.right) => _focus.player,
      (TvHeroControl.previous || TvHeroControl.play || TvHeroControl.next,
          TraversalDirection.up) =>
        _focus.player,
      (TvHeroControl.player, TraversalDirection.right) => _focus.settings,
      (TvHeroControl.player,
          TraversalDirection.left || TraversalDirection.down) =>
        _focus.next,
      (TvHeroControl.settings, TraversalDirection.left) =>
        hasHero ? _focus.player : null,
      (TvHeroControl.settings, TraversalDirection.down) =>
        hasHero ? _focus.next : null,
      _ => null,
    };
    final toRows = to == TraversalDirection.down &&
        target == null &&
        _shelves.isNotEmpty;
    if (toRows) {
      _focusRow(0);
    } else {
      target?.requestFocus();
    }
    if (target == _focus.play || target == _focus.previous) {
      widget.onFocusKey?.call('hero-play');
    }
    return KeyEventResult.handled;
  }

  /// Back: ends a move, or brings a lower row back to the hero. False when
  /// the screen has nothing to undo, and Back goes on.
  bool handleBack() {
    if (_move != null) {
      _giveUpMove();
      return true;
    }
    if (_pastFirstRow) {
      _focusHero();
      return true;
    }
    return false;
  }

  /// Whether Back has something to undo here.
  bool get handlesBack => _move != null || _pastFirstRow;

  // MARK: - Build

  @override
  Widget build(BuildContext context) {
    final hero = _hero;
    final heroStation = hero?.station;
    return DecoratedBox(
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [TvLook.backdropTop, TvLook.backdropBottom],
        ),
      ),
      child: _ordered.isEmpty
          ? const Center(
              child: CircularProgressIndicator(
                  color: TvColors.primary, strokeWidth: 2.5),
            )
          : CustomScrollView(
              controller: _page,
              physics: const NeverScrollableScrollPhysics(),
              // The rows near the screen stay built, so the focus can go
              // to the row under or over.
              scrollCacheExtent: const ScrollCacheExtent.pixels(600),
              slivers: [
                SliverToBoxAdapter(
                  child: TvHomeHero(
                    station: heroStation,
                    reason: hero?.reason ?? TvHeroReason.first,
                    playback: heroStation == null
                        ? TvPlayback.notCurrent
                        : _playbackOf(heroStation),
                    isConnecting: heroStation != null &&
                        _current?.id == heroStation.id &&
                        _loading,
                    isFavorite: heroStation != null &&
                        _favorites.contains(heroStation.slug),
                    categories: heroStation == null
                        ? const []
                        : TvHomeShelves.categoryNames(
                            heroStation.id as int, _shelves),
                    focus: _focus,
                    actions: TvHeroActions(
                      onPrevious: () => _heroSkip(-1),
                      onPlayPause: _heroPlayPause,
                      onNext: () => _heroSkip(1),
                      onOpenPlayer: _openPlayer,
                      onOpenSettings: widget.onOpenSettings,
                      onArrow: _heroArrow,
                    ),
                  ),
                ),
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
                const SliverToBoxAdapter(child: SizedBox(height: 300)),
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
        scroll: _focus.row(shelf.id),
        tile: (index) {
          final station = shelf.stations[index];
          final id = station.id as int;
          final moving = _move?.stationId == id &&
              shelf.kind == TvShelfKind.favorites;
          return TvStationTile(
            station: station,
            playback: _playbackOf(station),
            isFavorite: _favorites.contains(station.slug),
            focusNode: _focus.card(shelf.id, id),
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
    final cardsHeight = TvLook.rowFocusRoom +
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
        SizedBox(
          height: cardsHeight,
          child: ListView.builder(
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
          ),
        ),
      ],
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
          const Icon(Icons.favorite_rounded,
              color: TvColors.primary, size: 16),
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
