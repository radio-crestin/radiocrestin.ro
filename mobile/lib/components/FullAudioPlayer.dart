import 'dart:async';
import 'dart:io';
import 'dart:math' as math;

import 'package:device_info_plus/device_info_plus.dart';
import 'package:flutter/cupertino.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:like_button/like_button.dart';
import 'package:radio_crestin/theme.dart';
import 'package:radio_crestin/pages/HomePage.dart';
import 'package:radio_crestin/widgets/baked_decoration.dart';
import 'package:radio_crestin/widgets/share_sheet.dart';
import 'package:radio_crestin/services/song_like_service.dart';
import 'package:radio_crestin/widgets/review_modal.dart';
import 'package:radio_crestin/widgets/song_history_modal.dart';
import 'package:radio_crestin/widgets/station_reviews_modal.dart';
import '../services/analytics_service.dart';
import '../services/api_maintenance.dart';
import '../services/playlist_controller.dart';
import '../services/song_lyrics_service.dart';
import '../utils.dart';
import '../utils/song_youtube_link.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:get_it/get_it.dart';
import 'package:radio_crestin/services/station_data_service.dart';
import '../appAudioHandler.dart';
import '../types/Station.dart';
import '../widgets/station_announcements.dart';
import '../widgets/animated_play_button.dart';
import '../widgets/bottom_toast.dart';
import '../widgets/cast_button.dart';
import '../widgets/copied_toast.dart';
import '../widgets/lyrics_sheet.dart';
import '../widgets/panel_drag_region.dart';
import '../widgets/player_video_surface.dart';
import '../widgets/playlist_player_section.dart';
import '../widgets/shrink_to_fit_text.dart';
import '../widgets/sleep_timer_button.dart';
import '../widgets/sleep_timer_sheet.dart';
import '../widgets/song_actions_button.dart';
import '../widgets/song_search_tip.dart';
import '../widgets/video_overlay_controls.dart';
import '../widgets/youtube_iframe_player.dart';

/// Responsive sizing for the full-screen player, derived from the screen size.
@immutable
class PlayerLayoutMetrics {
  /// Side length of the square station artwork.
  final double thumbSize;

  /// Width of the song info row under the artwork.
  final double infoWidth;

  /// Size of the play/pause glyph; its round tap target is 16 wider.
  final double playIconSize;

  /// Size of the skip-forward / skip-back glyphs.
  final double skipIconSize;

  /// Horizontal gap between the play control and the skip controls.
  final double skipSpacing;

  const PlayerLayoutMetrics({
    required this.thumbSize,
    required this.infoWidth,
    required this.playIconSize,
    required this.skipIconSize,
    required this.skipSpacing,
  });
}

/// Gap between the screen edges and the song info below the artwork, and
/// the least gap around the artwork itself.
const double _artworkSideMargin = 24.0;

/// Largest share of the screen width the artwork takes: ~280pt on a
/// 402pt-wide phone, so it doesn't crowd the song and the controls.
const double _maxArtworkWidthFraction = 0.7;

/// Smallest artwork, and the floor of every upper `clamp` bound in
/// [computePlayerLayout], which keeps those bounds well-formed.
const double _minArtworkSize = 140.0;

/// Largest artwork, reached on tablets in portrait.
const double _maxArtworkSize = 480.0;

/// Gap under the portrait action row, above the panel's bottom inset. On
/// an iPhone with a home indicator the labels end on the 34pt safe-area
/// line (12 inset + 12 gap + the actions' 10 of padding), so the row sits
/// as low as it can without reaching into the indicator's area.
const double _bottomActionsGap = 12.0;

/// Height of the slot under the song where a playlist's audio clip shows
/// its seek bar. Every station keeps it, empty without a bar, so the
/// transport under it is in the same place for a radio, a TV channel, a
/// video and a YouTube clip.
const double _seekBarSlotHeight = 32.0;

/// Height of the portrait player besides the artwork and the text: drag
/// handle, header, the seek bar's slot, transport, action icons, bottom
/// inset and the gaps between them.
const double _fixedChromeHeight = 288.0 + _seekBarSlotHeight;

/// Height of the portrait player text, which grows with the system text
/// size: the song title slot, the artist line and the action labels.
const double _scalableTextHeight = 90.0;

/// Largest text scale the full player follows, about iOS's second
/// accessibility size. The player is one screen that never scrolls, so past
/// this its text stops growing; [computePlayerLayout] budgets up to it.
const double _maxTextScale = 2.0;

/// Largest text scale of the action labels: iOS's largest standard size.
/// Like a tab bar's labels they stay short, so all four keep one size and
/// fit the row on the narrowest phones.
const double _maxActionLabelTextScale = 1.35;

/// Computes the responsive player layout from the current screen size.
///
/// Pure and side-effect free so the sizing math can be unit tested. The
/// artwork takes [_maxArtworkWidthFraction] of the width when the panel is
/// tall enough, otherwise the height the rest of the player leaves, within
/// `[_minArtworkSize, _maxArtworkSize]`. The height left also sizes the
/// transport controls, so short phones get smaller ones. On phones the song
/// info spans the width between the [_artworkSideMargin]s, wider than the
/// artwork, so the title isn't squeezed; on tablets it lines up with the
/// capped artwork.
///
/// Guards the degenerate case where the panel is laid out before the window
/// has real dimensions (`MediaQuery.size == Size.zero`, common on iOS during
/// launch / return-from-background). A width-derived upper bound goes
/// negative there; when it fell below the lower bound, `num.clamp` threw
/// `ArgumentError: Invalid argument(s): 140.0` — the single highest-volume
/// crash in production (PostHog issue 019d8f95…, 1100+ occurrences). Every
/// upper bound is floored at [_minArtworkSize] so `clamp` stays well-formed.
PlayerLayoutMetrics computePlayerLayout({
  required double screenWidth,
  required double screenHeight,
  required double textScale,
}) {
  final scale = textScale.clamp(1.0, _maxTextScale);
  final panelHeight = screenHeight * 0.9;
  final heightForArtwork =
      panelHeight - _fixedChromeHeight - _scalableTextHeight * scale;

  final maxByWidth = (screenWidth - 2 * _artworkSideMargin)
      .clamp(_minArtworkSize, _maxArtworkSize)
      .toDouble();
  final maxByShare = (screenWidth * _maxArtworkWidthFraction)
      .clamp(_minArtworkSize, maxByWidth)
      .toDouble();
  final thumbSize =
      heightForArtwork.clamp(_minArtworkSize, maxByShare).toDouble();

  // Controls shrink with the height left on short screens: t=0 at 230 or
  // less (iPhone SE), t=1 at 350 or more (most phones).
  final t = ((heightForArtwork - 230.0) / 120.0).clamp(0.0, 1.0).toDouble();

  return PlayerLayoutMetrics(
    thumbSize: thumbSize,
    infoWidth: math.max(thumbSize, maxByWidth),
    playIconSize: 48.0 + 14.0 * t, // 48..62
    // The rewind / fast-forward glyphs fill less of their box than play's,
    // so they take a larger size to look as bold.
    skipIconSize: 40.0 + 8.0 * t, // 40..48
    // Without a disc behind play, the glyphs need the extra air.
    skipSpacing: 28.0 + 16.0 * t, // 28..44
  );
}

/// Sizes of the landscape transport controls.
typedef LandscapeTransportSizes = ({
  double playIconSize,
  double skipIconSize,
  double skipSpacing,
});

/// Height of the landscape right-hand column besides its text and the play
/// button: the station row (56), the seek bar's slot, the action icons with
/// their padding (44) and the least gaps between its three groups (2 × 14).
const double _landscapeChromeHeight = 128.0 + _seekBarSlotHeight;

/// Height of the landscape right-hand column text, which grows with the
/// system text size: the song title slot, the artist line and the action
/// labels.
const double _landscapeTextHeight = 94.0;

/// Room the play button's round tap target adds around its glyph.
const double _playTargetPadding = 16.0;

/// Sizes the landscape transport so the play button grows into the height
/// the rest of the right-hand column leaves, between 48 and 60.
///
/// The skip glyphs and their gaps follow the play button, so the cluster
/// keeps its proportions on every phone and tablet.
LandscapeTransportSizes computeLandscapeTransportSizes({
  required double columnHeight,
  required double textScale,
}) {
  final scale = textScale.clamp(1.0, _maxTextScale);
  final free = columnHeight -
      _landscapeChromeHeight -
      _landscapeTextHeight * scale -
      _playTargetPadding;
  final play = free.clamp(48.0, 60.0).toDouble();
  return (
    playIconSize: play,
    // The rewind / fast-forward glyphs fill less of their box than play's.
    skipIconSize: play * 0.7,
    // Close, so the three read as one cluster at the column's start; each
    // tap target still pads its glyph by 8.
    skipSpacing: play * 0.35,
  );
}

/// The song as copied to the clipboard: "title - artist".
String songClipboardText({required String title, required String artist}) =>
    _joinSongParts([title, artist]);

/// The YouTube search for the song: "artist - title".
String songSearchQuery({required String title, required String artist}) =>
    _joinSongParts([artist, title]);

/// Where a tap on the song [station] plays leads on YouTube: the song's own
/// video, else the search for it ([songSearchQuery]).
SongYoutubeLink songYoutubeLink(Station station) => SongYoutubeLink(
      youtubeUrl: station.songYoutubeUrl,
      searchQuery: songSearchQuery(
          title: station.songTitle, artist: station.songArtist),
    );

/// Joins only the parts the station named, so a song without an artist
/// isn't "title - ".
String _joinSongParts(List<String> parts) =>
    parts.where((part) => part.isNotEmpty).join(' - ');

class FullAudioPlayer extends StatefulWidget {
  final AppAudioHandler audioHandler;
  final CustomPanelController slidingUpPanelController;

  /// Room the content keeps clear of at the panel's bottom, which the
  /// backdrop still fills: the panel runs to the screen's edge, behind the
  /// home indicator or the navigation bar.
  final double bottomInset;

  /// How far the panel slides between closed and open, so a drag the player
  /// passes on to the panel moves it with the finger.
  final double panelTravel;

  const FullAudioPlayer({
    super.key,
    required this.audioHandler,
    required this.slidingUpPanelController,
    required this.panelTravel,
    this.bottomInset = 0.0,
  });

  @override
  _FullAudioPlayerState createState() => _FullAudioPlayerState();
}

class _FullAudioPlayerState extends State<FullAudioPlayer> {
  Station? currentStation;
  bool _isVideoMode = false;
  bool _audioOnlyFallback = false;

  /// What a playlist station plays: the item in the song's place.
  PlaylistNowPlaying _playlist = PlaylistNowPlaying.none;

  /// "Element indisponibil", when the playlist skips an item it can't play.
  OverlayEntry? _skipToast;

  /// Keeps the YouTube player, and the clip in it, when the phone turns and
  /// the player moves between the portrait and the landscape layouts.
  final _youtubeKey = GlobalKey();

  bool get _isPlaylist => currentStation?.isPlaylist ?? false;

  /// While the API is in maintenance ([ApiMaintenance]) the actions that
  /// need it are hidden: rating the song, its history, the reviews.
  bool _inMaintenance = ApiMaintenance.instance.isActive;

  /// Whether a playlist's YouTube clip takes the artwork's place.
  bool get _showsYoutube => _isPlaylist && _playlist.isYoutube;

  /// Whether a 16:9 video, a TV channel's, a clip's or YouTube's, takes the
  /// artwork's place.
  bool get _showsVideoBox => _isVideoMode || _showsYoutube;
  bool _panelExpanded = false;
  final List _subscriptions = [];
  List<String> _favoriteSlugs = [];
  final _playButtonKey = GlobalKey<AnimatedPlayButtonState>();
  final _videoFullscreen = VideoFullscreenHandle();
  // Lets the copy confirmation rise just above the bottom action row.
  final _actionRowKey = GlobalKey();
  // Replaced for every station: LikeButton plays its "liked" burst whenever
  // `isLiked` turns true on a live button, so reusing one would celebrate
  // each favorite that next/previous lands on instead of just showing it.
  // Also replaced when the station leaves the favorites, so a burst still
  // playing stops instead of going on around the empty heart.
  Key _likeButtonKey = UniqueKey();
  final StationDataService _stationDataService = GetIt.instance<StationDataService>();

  /// Whether the tip that a tap on the song searches YouTube is due (see
  /// [SongSearchTipMemory.isDue]). False until the preferences are read, so
  /// the tip never flashes for someone who already dismissed it.
  bool _songSearchTipDue = false;

  /// The line under the artwork: the song's title, or the station's name
  /// when it names no song, as everywhere in the app; a playlist's item.
  String _primaryLine() {
    final station = currentStation;
    if (station == null) return '';
    if (!station.isPlaylist) return station.songTitleOrStationName;
    final title = _playlist.item?.title ?? '';
    return title.isNotEmpty ? title : station.displayTitle;
  }

  /// The line under it: the song's artist, or where a playlist's item is in
  /// the list ("3 din 12").
  String _secondaryLine() {
    final station = currentStation;
    if (station == null) return '';
    return station.isPlaylist ? _playlist.position : station.songArtist;
  }

  /// Whether the station named its song, so a YouTube search can find it.
  bool get _hasSong {
    final s = currentStation;
    return s != null && (s.songTitle.isNotEmpty || s.songArtist.isNotEmpty);
  }

  /// The song search tip shows over the open player, while a song is named
  /// (a tap on the station's name in its place does nothing) and the
  /// artwork, not a video, is above.
  bool get _showSongSearchTip =>
      _songSearchTipDue && _panelExpanded && _hasSong && !_isVideoMode;

  /// Reads whether the song search tip is due.
  Future<void> _checkSongSearchTip() async {
    final due = await SongSearchTipMemory.isDue();
    if (mounted && due != _songSearchTipDue) {
      setState(() => _songSearchTipDue = due);
    }
  }

  /// Hides the song search tip for good. Also called for a search made
  /// before the tip ever showed: whoever found the search needs no tip.
  void _dismissSongSearchTip() {
    if (_songSearchTipDue) setState(() => _songSearchTipDue = false);
    SongSearchTipMemory.markSeen();
  }

  @override
  void initState() {
    super.initState();

    _checkSongSearchTip();

    // Seeded synchronously so the first frame already shows the right heart,
    // rather than one that fills in (and animates) a frame later.
    _favoriteSlugs = _stationDataService.favoriteStationSlugs.value;
    _subscriptions.add(_stationDataService.favoriteStationSlugs.stream.listen((slugs) {
      if (mounted) {
        setState(() {
          final slug = currentStation?.slug;
          if (slug != null &&
              _favoriteSlugs.contains(slug) &&
              !slugs.contains(slug)) {
            _likeButtonKey = UniqueKey();
          }
          _favoriteSlugs = slugs;
        });
      }
    }));

    currentStation = widget.audioHandler.currentStation.value;
    _subscriptions.add(widget.audioHandler.currentStation.stream.listen((Station? value) {
      if (mounted) {
        final stationChanged = value?.slug != currentStation?.slug;
        setState(() {
          if (stationChanged) {
            _likeButtonKey = UniqueKey();
          }
          currentStation = value;
        });
        _prefetchLyrics();
        // Starting a station is one of the actions that make the tip due,
        // so it can come due as the player shows the new station.
        if (stationChanged && !_songSearchTipDue) _checkSongSearchTip();
      }
    }));

    _subscriptions.add(ApiMaintenance.instance.active.stream
        .distinct()
        .listen((inMaintenance) {
      if (mounted && inMaintenance != _inMaintenance) {
        setState(() => _inMaintenance = inMaintenance);
      }
    }));

    _isVideoMode = widget.audioHandler.isVideoMode.value;
    _subscriptions.add(widget.audioHandler.isVideoMode.stream.listen((value) {
      if (mounted) {
        setState(() {
          _isVideoMode = value;
        });
      }
    }));

    _audioOnlyFallback = widget.audioHandler.audioOnlyFallback.value;
    _subscriptions.add(
        widget.audioHandler.audioOnlyFallback.stream.listen((value) {
      if (mounted) {
        setState(() {
          _audioOnlyFallback = value;
        });
      }
    }));

    if (GetIt.instance.isRegistered<PlaylistController>()) {
      _watchPlaylist(GetIt.instance<PlaylistController>());
    }

    // Whether the panel is expanded — gates the inline YouTube surface so it is
    // hidden (but still mounted + playing) while collapsed to the mini player.
    _panelExpanded = widget.slidingUpPanelController.isExpandedSubject.value;
    _subscriptions.add(
        widget.slidingUpPanelController.isExpandedSubject.stream.listen((value) {
      if (mounted) {
        setState(() {
          _panelExpanded = value;
        });
        _prefetchLyrics();
        // The actions made since the last check, such as starting the
        // station now playing, can have made the tip due.
        if (value && !_songSearchTipDue) _checkSongSearchTip();
      }
    }));
  }

  /// Whether the song heard has lyrics: the "Versuri" chip shows over its
  /// artwork. A video takes the artwork's place, so not in video mode.
  bool get _hasLyrics {
    final s = currentStation;
    return s != null && !_isVideoMode && SongLyricsStore.hasLyrics(s);
  }

  /// Fetches the song's lyrics as soon as its chip shows in the open
  /// player, so they open at once.
  void _prefetchLyrics() {
    if (_panelExpanded && _hasLyrics) {
      unawaited(SongLyricsStore.instance.load(currentStation!.songId));
    }
  }

  void _openLyrics() {
    final station = currentStation;
    if (station == null) return;
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'lyrics',
      'station_id': station.id,
      'station_slug': station.slug,
      'song_id': station.songId,
    });
    LyricsSheet.show(context, audioHandler: widget.audioHandler);
  }

  /// Follows what a playlist plays, and says so when it skips an item it
  /// can't play.
  void _watchPlaylist(PlaylistController playlist) {
    _subscriptions.add(PlaylistNowPlaying.watch(playlist).listen((value) {
      if (mounted) setState(() => _playlist = value);
    }));
    _subscriptions.add(playlist.transientMessages.stream.listen((message) {
      if (!mounted) return;
      removeBottomToast(_skipToast);
      _skipToast = showBottomToast(
        context,
        title: 'Element indisponibil',
        message: message,
        icon: Icons.skip_next_rounded,
        duration: const Duration(seconds: 2),
        onDismissed: () => _skipToast = null,
      );
    }));
  }

  @override
  void dispose() {
    for (final subscription in _subscriptions) {
      subscription.cancel();
    }
    removeBottomToast(_skipToast);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // Every kind of station, radio, TV or playlist, has the one layout: its
    // picture or video in the same box, then its song (a playlist's item),
    // the seek bar's slot, the transport and the actions, each in the same
    // place, so nothing moves between stations.
    //
    // Responsive layout derived from the available screen size. Extracted to a
    // pure, unit-tested function so the sizing math — including the degenerate
    // Size.zero case that used to throw ArgumentError from num.clamp — stays
    // verifiable. See computePlayerLayout above.
    // Aspect-specific lookups so keyboard viewInsets changes (e.g. the search
    // dialog opening above the panel) don't rebuild the player every frame.
    // In landscape the tall portrait column wastes the wide canvas, so we
    // switch to a TV-style split: artwork on the left, all metadata + controls
    // stacked in a column on the right. Applies to phones and tablets alike;
    // the split itself adapts to the short height of a phone in landscape (see
    // _buildLandscapeLayout). Any portrait orientation keeps the vertical
    // layout untouched.
    final isLandscape =
        MediaQuery.orientationOf(context) == Orientation.landscape;
    if (isLandscape) {
      return _buildLandscapeLayout(context);
    }

    final screen = MediaQuery.sizeOf(context);
    final layout = computePlayerLayout(
      screenWidth: screen.width,
      screenHeight: screen.height,
      textScale: MediaQuery.textScalerOf(context).scale(1.0),
    );

    return _PlayerPanel(
      bottomInset: widget.bottomInset,
      child: Column(
        children: [
          _buildDragHandle(context),
          const SizedBox(height: 6.0),
          _buildHeader(context, showCast: !_isPlaylist),
          const Spacer(flex: 2),
          _buildMediaSlot(context,
              thumbSize: layout.thumbSize, width: screen.width),
          const Spacer(flex: 3),
          SizedBox(width: layout.infoWidth, child: _buildSongInfo(context)),
          SizedBox(width: layout.infoWidth, child: _buildSeekBarSlot()),
          const Spacer(flex: 4),
          _buildTransportControls(
            context,
            playIconSize: layout.playIconSize,
            skipIconSize: layout.skipIconSize,
            skipSpacing: layout.skipSpacing,
          ),
          const Spacer(flex: 4),
          _buildBottomActionRow(context),
          const SizedBox(height: _bottomActionsGap),
        ],
      ),
    );
  }

  /// Landscape layout: artwork on the left, metadata + controls in a column on
  /// the right (mirrors the TV / Apple TV now-playing screen). Reuses the exact
  /// same content widgets as the portrait layout so behaviour and animations
  /// stay identical — only the arrangement changes.
  ///
  /// The right-hand column spans the panel's height, at most
  /// [_landscapeMaxColumnHeight], with its four groups spread evenly: the
  /// station and cast button at the top, the actions at the bottom, and the
  /// play button grown into the height left (see
  /// [computeLandscapeTransportSizes]). The [SingleChildScrollView] is an
  /// overflow safety net for large system text.
  Widget _buildLandscapeLayout(BuildContext context) {
    return _PlayerPanel(
      bottomInset: widget.bottomInset,
      // Sides only: the panel already keeps its content above the bottom
      // inset, so a bottom safe area would leave that space twice.
      child: SafeArea(
        top: false,
        bottom: false,
        child: Column(
          children: [
            _buildDragHandle(context),
            const SizedBox(height: 8.0),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16.0, 4.0, 16.0, 12.0),
                child: LayoutBuilder(
                  builder: (context, constraints) => _buildLandscapeSplit(
                    context,
                    width: constraints.maxWidth,
                    height: constraints.maxHeight,
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// Tallest landscape right-hand column, so a tablet's groups stay close
  /// together instead of spreading over its whole height.
  static const double _landscapeMaxColumnHeight = 460.0;

  /// Gap between the landscape media and the right-hand column.
  static const double _landscapeMediaGap = 40.0;

  /// The landscape media on the left and the info column on the right.
  Widget _buildLandscapeSplit(
    BuildContext context, {
    required double width,
    required double height,
  }) {
    final (double slotW, double slotH) = _landscapeMediaSize(
      maxWidth: width,
      maxHeight: height,
      isVideo: _showsVideoBox,
    );
    return Row(
      children: [
        SizedBox(
          width: slotW,
          height: slotH,
          child: Center(
            child: _buildArtwork(context, slotW, videoWidth: slotW),
          ),
        ),
        const SizedBox(width: _landscapeMediaGap),
        Expanded(
          child: Center(
            child: SingleChildScrollView(
              // The home page's list is the page's scroll view. Attached to
              // the PrimaryScrollController too, this one made two, and a
              // keyboard's arrow or space key on iPad threw "Too many
              // elements" (ScrollAction reads the controller's single
              // position).
              primary: false,
              child: _buildLandscapeInfoColumn(
                context,
                height: math.min(height, _landscapeMaxColumnHeight),
              ),
            ),
          ),
        ),
      ],
    );
  }

  /// Station and song, transport, and actions, spread over [height].
  Widget _buildLandscapeInfoColumn(
    BuildContext context, {
    required double height,
  }) {
    final sizes = computeLandscapeTransportSizes(
      columnHeight: height,
      textScale: MediaQuery.textScalerOf(context).scale(1.0),
    );
    // A minimum, not a fixed height: inside the scroll view the column
    // spreads its groups over it, and grows past it for large text.
    return ConstrainedBox(
      constraints: BoxConstraints(minHeight: height),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // The song stays right under the station it plays on.
          Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Row(
                children: [
                  Expanded(
                    child: _buildStationTitle(
                      context,
                      textAlign: TextAlign.start,
                    ),
                  ),
                  if (_isPlaylist)
                    const SizedBox.square(dimension: PlayerCastButton.size)
                  else
                    _buildCastButton(context),
                ],
              ),
              _buildSongInfo(context, textSizes: _landscapeSongTextSizes),
              _buildSeekBarSlot(),
            ],
          ),
          _buildTransportControls(
            context,
            playIconSize: sizes.playIconSize,
            skipIconSize: sizes.skipIconSize,
            skipSpacing: sizes.skipSpacing,
            alignStart: true,
          ),
          _buildBottomActionRow(context, alignStart: true),
        ],
      ),
    );
  }

  /// Size of the landscape left media slot as `(width, height)`.
  ///
  /// Audio artwork is square and fills the available height, capped so the
  /// info column keeps room. Video is 16:9, its controls over it, and capped
  /// so the column keeps at least ~45% of the width. Every `clamp`
  /// upper bound is floored at its lower bound so the math is well-formed
  /// even mid-drag / split-screen (see the
  /// crash guard on [computePlayerLayout]).
  (double, double) _landscapeMediaSize({
    required double maxWidth,
    required double maxHeight,
    required bool isVideo,
  }) {
    if (isVideo) {
      // Never let the 16:9 stage swallow more than 55% of the width, so the
      // info column always keeps >=45%.
      final maxVideoWidth =
          (maxWidth * 0.55).clamp(140.0, double.infinity).toDouble();
      var videoH = maxHeight.clamp(120.0, 360.0).toDouble();
      var videoW = videoH * 16.0 / 9.0;
      if (videoW > maxVideoWidth) {
        videoW = maxVideoWidth;
        videoH = videoW * 9.0 / 16.0;
      }
      return (videoW, videoH);
    }

    // Square artwork a little shorter than the row, so it doesn't crowd the
    // info column, and never wider than 40% of the row.
    final maxByWidth =
        (maxWidth * 0.40).clamp(140.0, double.infinity).toDouble();
    final artSize = (maxHeight * 0.85)
        .clamp(140.0, 360.0)
        .clamp(140.0, maxByWidth)
        .toDouble();
    return (artSize, artSize);
  }

  /// The rounded drag handle at the top of the sliding panel, as muted as
  /// the sleep sheet's grabber.
  Widget _buildDragHandle(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    return Container(
      margin: const EdgeInsets.only(top: 3.0),
      width: 36,
      height: 4,
      decoration: BoxDecoration(
        color: theme.colorScheme.onSurface
            .withValues(alpha: isDark ? 0.35 : 0.22),
        borderRadius: const BorderRadius.all(Radius.circular(12.0)),
      ),
    );
  }

  /// The station name with the cast button on its right. An empty slot of
  /// the button's size on the left keeps the name centered over the
  /// artwork; without [showCast] a second one takes the button's place.
  ///
  /// The button's 56pt target reaches to 4pt from the screen edge, so the
  /// icon sits where it did in a 48pt target.
  Widget _buildHeader(BuildContext context, {bool showCast = true}) {
    const slot = SizedBox.square(dimension: PlayerCastButton.size);
    // The station's announcements bell sits left of the cast button; an
    // empty slot on the left keeps the name centered.
    return StationNewsBuilder(
      station: currentStation,
      builder: (context, news) {
        final hasBell = news.items.isNotEmpty;
        return Padding(
          padding: const EdgeInsets.symmetric(horizontal: 4.0),
          child: Row(
            children: [
              slot,
              if (hasBell) slot,
              Expanded(child: _buildStationTitle(context)),
              if (hasBell)
                StationAnnouncementsBell(
                  station: currentStation,
                  place: StationBellPlace.fullPlayer,
                ),
              showCast ? _buildCastButton(context) : slot,
            ],
          ),
        );
      },
    );
  }

  /// Opens the device sheet: Chromecast, AirPlay, TV and car.
  Widget _buildCastButton(BuildContext context) {
    return PlayerCastButton(
      onPressed: () {
        AnalyticsService.instance.capture('button_clicked', {'button_name': 'cast', 'station_id': currentStation?.id, 'station_slug': currentStation?.slug});
        showCastDevicePicker(context, source: 'full_player');
      },
    );
  }

  /// Smallest size of the station name, which never wraps. The longest names
  /// (~28 characters) fit on one line by 16px on a 360pt-wide phone; past
  /// that the name ends in an ellipsis.
  static const double _stationTitleMinFontSize = 16;

  /// The station name, crossfading between stations. A name too long for
  /// 18px shrinks to fit one line, so the header keeps its height and the
  /// artwork below never moves between stations.
  Widget _buildStationTitle(
    BuildContext context, {
    TextAlign textAlign = TextAlign.center,
  }) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 250),
      transitionBuilder: (Widget child, Animation<double> animation) {
        return FadeTransition(opacity: animation, child: child);
      },
      child: ShrinkToFitText(
        currentStation?.displayTitle ?? "",
        key: ValueKey('title-${currentStation?.id}'),
        style: const TextStyle(
          fontWeight: FontWeight.bold,
          fontSize: 18,
        ),
        minFontSize: _stationTitleMinFontSize,
        textAlign: textAlign,
      ),
    );
  }

  /// Smallest size of a one-line song title. The title shares its row with
  /// the like / dislike buttons, so one too long for this wraps to two lines
  /// rather than shrinking to a small single line.
  static const double _songTitleMinFontSize = 20;

  /// Smallest size of a song title wrapped to two lines.
  static const double _songTitleTwoLineMinFontSize = 15;

  /// Song title and artist sizes under the portrait artwork.
  static const _portraitSongTextSizes = (title: 22.0, artist: 15.0);

  /// Song title and artist sizes in landscape, where the song heads a wide
  /// column.
  static const _landscapeSongTextSizes = (title: 26.0, artist: 17.0);

  /// The primary song line, crossfading on change. Its height is fixed: a
  /// title too long for [fontSize] shrinks a little, then wraps to two
  /// lines, so the controls below never shift when the song changes.
  Widget _buildSongTitle(BuildContext context, {required double fontSize}) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 250),
      transitionBuilder: (Widget child, Animation<double> animation) {
        return FadeTransition(opacity: animation, child: child);
      },
      child: ShrinkToFitText(
        _primaryLine(),
        key: ValueKey('song-${_primaryLine()}-${currentStation?.id}'),
        textAlign: TextAlign.start,
        minFontSize: _songTitleMinFontSize,
        twoLineMinFontSize: _songTitleTwoLineMinFontSize,
        style: TextStyle(
          fontSize: fontSize,
          fontWeight: FontWeight.bold,
        ),
      ),
    );
  }

  /// The song artist line, crossfading on change.
  Widget _buildArtist(BuildContext context, {required double fontSize}) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 250),
      transitionBuilder: (Widget child, Animation<double> animation) {
        return FadeTransition(opacity: animation, child: child);
      },
      // Full width, so the outgoing and incoming names share a start edge
      // while they crossfade.
      child: Align(
        key: ValueKey('artist-${_secondaryLine()}-${currentStation?.id}'),
        alignment: AlignmentDirectional.centerStart,
        child: Text(
          _secondaryLine(),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontSize: fontSize,
            color: Theme.of(context).textSecondary,
          ),
        ),
      ),
    );
  }

  /// The song title and artist, with the like / dislike buttons on their
  /// right. A tap on the song opens it on YouTube (its own video, else a
  /// search) and a long press opens a menu to copy it or open it there;
  /// with no song named (the station's name in its place) the text is not
  /// a button.
  Widget _buildSongInfo(
    BuildContext context, {
    ({double title, double artist}) textSizes = _portraitSongTextSizes,
  }) {
    final station = currentStation;
    final songId = station?.songId ?? -1;
    return Row(
      children: [
        Expanded(
          child: SongSearchTip(
            visible: _showSongSearchTip,
            onDismiss: _dismissSongSearchTip,
            child: PanelDragRegion(
              controller: widget.slidingUpPanelController,
              travel: widget.panelTravel,
              child: SongActionsButton(
                onSearch: _hasSong ? _openSongOnYoutube : null,
                opensVideo:
                    station != null && songYoutubeLink(station).isVideo,
                onCopy: _hasSong ? _copySong : null,
                onMenuOpened: _trackSongMenuOpened,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    _buildSongTitle(context, fontSize: textSizes.title),
                    const SizedBox(height: 4),
                    _buildArtist(context, fontSize: textSizes.artist),
                  ],
                ),
              ),
            ),
          ),
        ),
        const SizedBox(width: 16),
        // A playlist's items are not songs to rate, and nothing is rated
        // while the API is in maintenance; their room stays, so the title
        // wraps as a song's does.
        Visibility(
          visible: !_isPlaylist && !_inMaintenance,
          maintainSize: true,
          maintainAnimation: true,
          maintainState: true,
          child: _RatingButtons(
            likeStatus:
                GetIt.instance<SongLikeService>().getLikeStatus(songId),
            onLike: () {
              AnalyticsService.instance.capture('button_clicked', {'button_name': 'like_song', 'station_id': currentStation?.id, 'station_slug': currentStation?.slug, 'song_id': currentStation?.songId});
              _showReviewModal(context, initialStars: 5);
            },
            onDislike: () {
              AnalyticsService.instance.capture('button_clicked', {'button_name': 'dislike_song', 'station_id': currentStation?.id, 'station_slug': currentStation?.slug, 'song_id': currentStation?.songId});
              _showReviewModal(context, initialStars: 1);
            },
          ),
        ),
      ],
    );
  }

  /// The slot under the song where a playlist's audio clip shows its seek
  /// bar: the same height, empty, for every other station.
  Widget _buildSeekBarSlot() => SizedBox(
        height: _seekBarSlotHeight,
        child: _isPlaylist &&
                GetIt.instance.isRegistered<PlaylistController>()
            ? PlaylistSeekBar(audioHandler: widget.audioHandler)
            : null,
      );

  /// Transport controls: prev | play/pause | next, as bare glyphs in the
  /// text color, the way Apple Music shows them. [alignStart] lines the
  /// cluster up with the text of the landscape right-hand column. Skipping
  /// leaves the song search tip up, for the next station's song.
  Widget _buildTransportControls(
    BuildContext context, {
    required double playIconSize,
    required double skipIconSize,
    required double skipSpacing,
    bool alignStart = false,
  }) {
    final glyphColor = Theme.of(context).colorScheme.onSurface;
    final row = Row(
      mainAxisAlignment:
          alignStart ? MainAxisAlignment.start : MainAxisAlignment.center,
      children: <Widget>[
        SongSearchTipTapRegion(
          child: IconButton(
            tooltip: _isPlaylist ? 'Elementul anterior' : 'Postul anterior',
            iconSize: skipIconSize,
            color: glyphColor,
            onPressed: () {
              _playButtonKey.currentState?.notifyWillPlay();
              widget.audioHandler.skipToPrevious();
            },
            icon: const Icon(Icons.fast_rewind_rounded),
          ),
        ),
        SizedBox(width: skipSpacing),
        AnimatedPlayButton(
          key: _playButtonKey,
          playbackStateStream: widget.audioHandler.playbackState,
          iconSize: playIconSize,
          iconColor: glyphColor,
          onPlay: widget.audioHandler.play,
          onPause: widget.audioHandler.pause,
        ),
        SizedBox(width: skipSpacing),
        SongSearchTipTapRegion(
          child: IconButton(
            tooltip: _isPlaylist ? 'Elementul următor' : 'Postul următor',
            iconSize: skipIconSize,
            color: glyphColor,
            onPressed: () {
              _playButtonKey.currentState?.notifyWillPlay();
              widget.audioHandler.skipToNext();
            },
            icon: const Icon(Icons.fast_forward_rounded),
          ),
        ),
      ],
    );
    if (!alignStart) return row;
    // The rewind button pads its icon by 8, and the glyph starts 2.5/24 into
    // the icon, so the row moves left by as much for the glyph, not its tap
    // target, to line up with the text.
    final glyphInset = 8 + skipIconSize * 2.5 / 24;
    return Transform.translate(offset: Offset(-glyphInset, 0), child: row);
  }

  /// Bottom action row: favorit | somn | trimite | istoric.
  /// Portrait gives each action an equal share of the width; [alignStart]
  /// lines them up from the start of the landscape right-hand column, an
  /// even gap apart.
  Widget _buildBottomActionRow(BuildContext context,
      {bool alignStart = false}) {
    final actions = <Widget>[
      _buildFavoriteButton(context),
      SleepTimerButton(
        service: widget.audioHandler.sleepTimer,
        onTap: () {
          AnalyticsService.instance.capture('button_clicked', {'button_name': 'sleep_timer', 'station_id': currentStation?.id, 'station_slug': currentStation?.slug});
          _showSleepTimerSheet(context);
        },
      ),
      _buildActionButton(
        context,
        icon: _shareIcon(context),
        label: 'Trimite',
        onTap: () {
          AnalyticsService.instance.capture('button_clicked', {'button_name': 'share', 'station_id': currentStation?.id, 'station_slug': currentStation?.slug, 'song_id': currentStation?.songId});
          _showShareSheet(context);
        },
      ),
      // A radio's recent songs; a playlist's items, as Apple TV has them.
      // The songs and the reviews come from the API: none while it is in
      // maintenance.
      if (_isPlaylist)
        _buildActionButton(
          context,
          icon: Icons.queue_music_rounded,
          label: 'Listă',
          onTap: () => _showPlaylistItems(context),
        )
      else if (!_inMaintenance)
        _buildActionButton(
          context,
          icon: Icons.history,
          label: 'Istoric',
          onTap: () => _showSongHistory(context),
        ),
      if (!_inMaintenance)
        _buildActionButton(
          context,
          icon: Icons.star_rounded,
          iconColor: (currentStation?.averageRating ?? 0) > 0
              ? AppColors.rating
              : null,
          label: 'Recenzii',
          onTap: () => _showReviews(context),
        ),
    ];

    // Keyed here: withClampedTextScaling drops the key it is given.
    return KeyedSubtree(
      key: _actionRowKey,
      child: MediaQuery.withClampedTextScaling(
        maxScaleFactor: _maxActionLabelTextScale,
        child: alignStart
            ? _StartAlignedActions(actions: actions)
            // On tablets the row spans no wider than the largest artwork and
            // its margins, so the actions stay close together.
            : ConstrainedBox(
                constraints: const BoxConstraints(
                  maxWidth: _maxArtworkSize + 2 * _artworkSideMargin,
                ),
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 8.0),
                  child: Row(
                    children: [
                      for (final action in actions) Expanded(child: action),
                    ],
                  ),
                ),
              ),
      ),
    );
  }

  /// The favorite toggle, which bursts into bubbles when favoriting.
  ///
  /// The tap goes to the handler, not to `LikeButton`, which ignores taps
  /// while it animates (up to a second): every tap flips the favorite, so
  /// a second one undoes the first at once. `LikeButton` only draws it.
  Widget _buildFavoriteButton(BuildContext context) {
    return InkWell(
      customBorder: const CircleBorder(),
      onTap: () {
        final station = currentStation;
        if (station == null) return;
        AnalyticsService.instance.capture('button_clicked', {'button_name': 'favorite', 'station_id': station.id, 'station_slug': station.slug});
        widget.audioHandler.toggleStationFavorite(station);
      },
      child: Padding(
        padding: const EdgeInsets.all(10.0),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            // Sized like the other actions' icons so the labels line up;
            // the bubbles overflow it. LikeButton is a Row as wide as it is
            // allowed; IntrinsicWidth keeps it, and so the action, as narrow
            // as its heart.
            IntrinsicWidth(
              child: IgnorePointer(
                child: LikeButton(
                  key: _likeButtonKey,
                  size: 24,
                  bubblesSize: 30,
                  isLiked: currentStation != null &&
                      _favoriteSlugs.contains(currentStation!.slug),
                  likeBuilder: (bool isLiked) {
                    return Icon(
                      isLiked
                          ? Icons.favorite_sharp
                          : Icons.favorite_border_sharp,
                      color: isLiked
                          ? Theme.of(context).primaryColor
                          : Theme.of(context).colorScheme.onSurface,
                      size: 23,
                    );
                  },
                ),
              ),
            ),
            const _ActionLabel('Favorit'),
          ],
        ),
      ),
    );
  }

  /// Gap between the screen edges and the video: almost the whole width,
  /// as in the YouTube app.
  static const double _videoSideMargin = 8.0;

  /// The artwork, or in video mode the video, in a slot of the artwork's
  /// height, so the title and the controls under it stay in place between a
  /// radio and a video. The 16:9 video spans the [width] but its margins,
  /// and is centered in the slot (narrower when the slot is too short).
  Widget _buildMediaSlot(
    BuildContext context, {
    required double thumbSize,
    required double width,
  }) {
    final videoWidth = math.max(
      math.min(width - 2 * _videoSideMargin, thumbSize * 16 / 9),
      0.0,
    );
    return SizedBox(
      width: width,
      height: thumbSize,
      child: Center(
        child: _buildArtwork(context, thumbSize, videoWidth: videoWidth),
      ),
    );
  }

  /// The square artwork of [thumbSize] or, for a video (a TV channel's, a
  /// playlist's clip or a YouTube clip), the 16:9 video, [videoWidth] wide.
  Widget _buildArtwork(
    BuildContext context,
    double thumbSize, {
    required double videoWidth,
  }) {
    if (_showsVideoBox) {
      // The picture with its controls over it, as in the YouTube app; the
      // station, song and transport stay around it as for a radio.
      return SizedBox(
        key: const ValueKey('player-video-surface'),
        width: videoWidth,
        height: videoWidth * 9 / 16,
        child: _showsYoutube ? _buildYoutube() : _buildVideoStage(),
      );
    }

    // The "Versuri" chip stays over the artwork while songs with lyrics
    // follow one another, and fades on its own; the shadow overflows.
    return SizedBox.square(
      dimension: thumbSize,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          _buildThumbnail(context, thumbSize),
          PositionedDirectional(
            end: 2,
            bottom: 2,
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 200),
              child: _hasLyrics
                  ? LyricsChip(
                      key: const ValueKey('lyrics-chip'),
                      onPressed: _openLyrics,
                    )
                  : const SizedBox.shrink(),
            ),
          ),
        ],
      ),
    );
  }

  /// The media_kit video: a TV channel, live, or a playlist's clip, with its
  /// seek bar and the previous and next clip over the picture.
  Widget _buildVideoStage() {
    final station = currentStation;
    const radius = BorderRadius.all(Radius.circular(AppRadius.artwork));
    if (_isPlaylist && GetIt.instance.isRegistered<PlaylistController>()) {
      final item = _playlist.item;
      final seconds = item?.durationSeconds;
      return VideoPlayerStage(
        videoService: widget.audioHandler.videoService,
        fullscreen: _videoFullscreen,
        title: item?.title ?? station?.displayTitle ?? '',
        showTransport: true,
        onPlay: widget.audioHandler.play,
        onPause: widget.audioHandler.pause,
        onSkipNext: widget.audioHandler.skipToNext,
        onSkipPrevious: widget.audioHandler.skipToPrevious,
        onSeek: GetIt.instance<PlaylistController>().seek,
        // The seek bar works before the player knows the clip's length.
        fallbackDuration: seconds != null ? Duration(seconds: seconds) : null,
        borderRadius: radius,
        artworkUrl: item?.thumbnailUrl ?? station?.thumbnailUrl,
      );
    }
    final isLive = station?.isTv ?? false;
    return VideoPlayerStage(
      videoService: widget.audioHandler.videoService,
      fullscreen: _videoFullscreen,
      title: station?.displayTitle ?? '',
      isLive: isLive,
      onPlay: widget.audioHandler.play,
      onPause: widget.audioHandler.pause,
      onSeek: isLive ? null : widget.audioHandler.seek,
      borderRadius: radius,
      artworkUrl: station?.thumbnailUrl,
    );
  }

  /// A playlist's YouTube clip. It stays in the tree while the panel is
  /// closed, so the clip plays on under the mini player: only its picture
  /// hides (the webview follows this placeholder from the app's overlay).
  Widget _buildYoutube() {
    return ClipRRect(
      borderRadius: const BorderRadius.all(Radius.circular(AppRadius.artwork)),
      child: Offstage(
        offstage: !_panelExpanded,
        child: YoutubeIframePlayer(
          key: _youtubeKey,
          item: _playlist.item!,
          controller: GetIt.instance<PlaylistController>(),
        ),
      ),
    );
  }

  /// The artwork's picture: the song's or the station's, or a playlist
  /// item's (the station's when it has none).
  Widget _buildPicture(int pixels) {
    final station = currentStation!;
    if (!station.isPlaylist) {
      return station.displayThumbnail(cacheWidth: pixels, sourceWidth: pixels);
    }
    final itemUrl = _playlist.item?.thumbnailUrl ?? '';
    return Utils.displayImage(
      itemUrl.isNotEmpty ? itemUrl : station.thumbnailUrl ?? '',
      fallbackImageUrl: station.thumbnailUrl,
      cache: true,
      cacheWidth: pixels,
    );
  }

  /// The station's or the song's artwork, crossfading between songs.
  Widget _buildThumbnail(BuildContext context, double thumbSize) {
    // Decoded, and fetched from the image CDN, at the size it is drawn, so
    // the artwork stays sharp on 3x screens.
    final pixels = (thumbSize * MediaQuery.devicePixelRatioOf(context)).ceil();
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 300),
      transitionBuilder: (Widget child, Animation<double> animation) {
        return FadeTransition(opacity: animation, child: child);
      },
      child: Container(
        key: ValueKey('thumb-${currentStation?.id}-'
            '${_isPlaylist ? _playlist.item?.id : currentStation?.songId}'),
        width: thumbSize,
        height: thumbSize,
        decoration: BoxDecoration(
          color: Theme.of(context).colorScheme.surface,
          borderRadius:
              const BorderRadius.all(Radius.circular(AppRadius.artwork)),
          boxShadow: [
            BoxShadow(
              color: Colors.grey.withValues(alpha: 0.35),
              blurRadius: 4,
              offset: const Offset(2, 3),
            ),
          ],
        ),
        child: ClipRRect(
          borderRadius:
              const BorderRadius.all(Radius.circular(AppRadius.artwork)),
          child: Stack(
            fit: StackFit.expand,
            children: [
              if (currentStation != null) _buildPicture(pixels),
              // "Doar audio" chip when a TV channel's or a clip's video
              // couldn't render and playback fell back to audio-only.
              if (_audioOnlyFallback)
                const Positioned(
                  top: 8,
                  left: 8,
                  child: AudioOnlyChip(),
                ),
            ],
          ),
        ),
      ),
    );
  }

  /// The platform's own share icon: the square with an arrow on iOS, the
  /// three linked dots on Android.
  IconData _shareIcon(BuildContext context) =>
      switch (Theme.of(context).platform) {
        TargetPlatform.iOS || TargetPlatform.macOS => CupertinoIcons.share,
        _ => Icons.share_outlined,
      };

  /// An icon over its label, for the action rows at the bottom.
  /// One of the actions under the controls; [iconColor] defaults to the
  /// text color.
  Widget _buildActionButton(
    BuildContext context, {
    required IconData icon,
    required String label,
    required VoidCallback onTap,
    Color? iconColor,
  }) {
    return InkWell(
      customBorder: const CircleBorder(),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.all(10.0),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              icon,
              size: 24,
              color: iconColor ?? Theme.of(context).colorScheme.onSurface,
            ),
            _ActionLabel(label),
          ],
        ),
      ),
    );
  }

  void _showReviewModal(BuildContext context, {required int initialStars}) async {
    if (currentStation == null) return;
    final songId = currentStation!.songId;
    final likeService = GetIt.instance<SongLikeService>();
    final currentStatus = likeService.getLikeStatus(songId);
    // Check if this tap is removing an existing like/dislike
    final isRemoving = (initialStars >= 4 && currentStatus == 1) ||
        (initialStars < 4 && currentStatus == -1);
    // Toggle the like/dislike status
    if (initialStars >= 4) {
      await widget.audioHandler.customAction('likeSong');
    } else {
      await widget.audioHandler.customAction('dislikeSong');
    }
    if (mounted) setState(() {});
    // Only show review modal when adding, not when removing
    if (isRemoving) return;
    if (!context.mounted) return;
    ReviewModal.show(
      context,
      stationId: currentStation!.id,
      stationTitle: currentStation!.title,
      songId: currentStation!.songId,
      songTitle: currentStation!.songTitle,
      songArtist: currentStation!.songArtist,
      initialStars: initialStars,
    );
  }

  /// Opens the sheet that invites a friend to the current station.
  void _showShareSheet(BuildContext context) {
    ShareSheet.showForStation(
      context,
      station: currentStation,
      client: widget.audioHandler.graphqlClient,
    );
  }

  /// Opens the songs the current station played lately.
  void _showPlaylistItems(BuildContext context) {
    final station = currentStation;
    if (station == null) return;
    AnalyticsService.instance.capture('button_clicked', {'button_name': 'playlist_items', 'station_id': station.id, 'station_slug': station.slug});
    PlaylistItemsSheet.show(
      context,
      stationThumbnailUrl: station.thumbnailUrl,
    );
  }

  void _showSongHistory(BuildContext context) {
    final station = currentStation;
    if (station == null) return;
    AnalyticsService.instance.capture('button_clicked', {'button_name': 'song_history', 'station_id': station.id, 'station_slug': station.slug});
    SongHistoryModal.show(
      context,
      stationSlug: station.slug,
      stationThumbnailUrl: station.thumbnailUrl,
      playedCutoff: () => _stationDataService.playedCutoffFor(station.id),
    );
  }

  /// Opens the station's reviews, with the station's replies under them.
  void _showReviews(BuildContext context) {
    final station = currentStation;
    if (station == null) return;
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'station_reviews',
      'station_id': station.id,
      'station_slug': station.slug,
    });
    StationReviewsModal.show(
      context,
      stationId: station.id,
      stationTitle: station.displayTitle,
      averageRating: station.averageRating,
      reviewCount: station.reviewCount,
    );
  }

  /// Opens the playing song on YouTube, in the YouTube app when it is
  /// installed: its own video when it has one, else a search for it.
  Future<void> _openSongOnYoutube() async {
    final station = currentStation;
    if (station == null) return;
    // Using it is the lesson the tip teaches.
    _dismissSongSearchTip();
    final link = songYoutubeLink(station);
    AnalyticsService.instance.capture('button_clicked', {'button_name': 'youtube_search', 'station_id': station.id, 'station_slug': station.slug, 'song_id': station.songId, 'song_title': station.songTitle, 'youtube_link': link.analyticsKind});
    try {
      await launchUrl(link.uri, mode: LaunchMode.externalApplication);
    } catch (_) {
      // Neither the YouTube app nor a browser could take the link; nothing
      // else to offer from here.
    }
  }

  void _trackSongMenuOpened() {
    AnalyticsService.instance.capture('button_clicked', {'button_name': 'song_menu', 'station_id': currentStation?.id, 'station_slug': currentStation?.slug, 'song_id': currentStation?.songId});
  }

  /// Copies the playing song as "title - artist", with the platform's
  /// success haptic, and confirms it on screen unless the system already
  /// does.
  ///
  /// No sound: neither platform plays one for a copy, and it would land on
  /// top of the station the user is listening to.
  Future<void> _copySong() async {
    final station = currentStation;
    if (station == null) return;
    AnalyticsService.instance.capture('button_clicked', {'button_name': 'copy_song', 'station_id': station.id, 'station_slug': station.slug, 'song_id': station.songId, 'song_title': station.songTitle});
    try {
      await Clipboard.setData(ClipboardData(
        text: songClipboardText(
          title: station.songTitle,
          artist: station.songArtist,
        ),
      ));
    } catch (_) {
      return;
    }
    HapticFeedback.successNotification();
    if (await _systemConfirmsCopies() || !mounted) return;
    CopiedToast.show(
      context,
      message: 'Detalii copiate',
      bottom: _aboveActionRow(),
    );
  }

  /// How far above the screen's bottom edge a toast clears the bottom
  /// action row, so it never covers those buttons; null if the row isn't
  /// laid out.
  double? _aboveActionRow() {
    final row = _actionRowKey.currentContext?.findRenderObject();
    if (row is! RenderBox || !row.hasSize) return null;
    final rowTop = row.localToGlobal(Offset.zero).dy;
    return MediaQuery.sizeOf(context).height - rowTop + 8;
  }

  /// Whether the system shows its own confirmation of a copy, as Android
  /// does from 13 on; a second one from the app would only repeat it.
  static Future<bool> _systemConfirmsCopies() async {
    if (!Platform.isAndroid) return false;
    try {
      final info = await DeviceInfoPlugin().androidInfo;
      return info.version.sdkInt >= 33;
    } catch (_) {
      return false;
    }
  }

  /// Opens the sleep timer sheet.
  void _showSleepTimerSheet(BuildContext context) {
    SleepTimerSheet.show(
      context,
      service: widget.audioHandler.sleepTimer,
      onDurationChosen: (duration) => AnalyticsService.instance.capture(
        'button_clicked',
        {
          'button_name': 'sleep_timer_set',
          'duration_minutes': duration.inMinutes,
        },
      ),
      onCancelled: () => AnalyticsService.instance.capture(
        'button_clicked',
        {'button_name': 'sleep_timer_cancel'},
      ),
    );
  }
}

/// The sliding panel's background: rounded top corners over the brand
/// backdrop, which glows behind the artwork and keeps its tint all the way
/// to the bottom edge, [bottomInset] under the content.
///
/// A transparent [Material] sits above the gradient so the buttons' ripples
/// show: an [InkWell] paints on its nearest Material, which would otherwise
/// be the page under the panel, covered by the gradient.
class _PlayerPanel extends StatelessWidget {
  const _PlayerPanel({required this.bottomInset, required this.child});

  final double bottomInset;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return BakedDecoration(
      decoration: BoxDecoration(
        borderRadius: const BorderRadius.only(
          topLeft: Radius.circular(16.0),
          topRight: Radius.circular(16.0),
        ),
        // An ellipse wider than the panel, centred 18% down, so the glow
        // spreads across the top and reaches the bottom edge only at its
        // darkest.
        gradient: RadialGradient(
          center: _backdropCenter,
          // The transform's radii are fractions of a radius-1 circle, the
          // shortest side; the default radius is half of that.
          radius: 1.0,
          colors: isDark
              ? AppColors.darkPlayerBackdrop
              : AppColors.lightPlayerBackdrop,
          stops: const [0.0, 0.55, 1.0],
          transform: const _EllipticalGradientTransform(
            center: _backdropCenter,
            radii: Size(1.3, 0.75),
          ),
        ),
      ),
      child: Material(
        type: MaterialType.transparency,
        child: Padding(
          padding: EdgeInsets.only(bottom: bottomInset),
          child: MediaQuery.removePadding(
            context: context,
            removeTop: true,
            child: MediaQuery.withClampedTextScaling(
              maxScaleFactor: _maxTextScale,
              child: child,
            ),
          ),
        ),
      ),
    );
  }
}

/// Where the player backdrop's glow is brightest: centred, 18% down.
const Alignment _backdropCenter = Alignment(0.0, -0.64);

/// Stretches a [RadialGradient] of radius 1 into an ellipse whose radii are
/// fractions of the painted box's width and height, as CSS's
/// `radial-gradient(130% 75% at 50% 18%)` does. A plain [RadialGradient] is a
/// circle sized by the box's shortest side.
class _EllipticalGradientTransform extends GradientTransform {
  const _EllipticalGradientTransform({
    required this.center,
    required this.radii,
  });

  /// The gradient's centre, which the stretch keeps in place.
  final Alignment center;

  /// The ellipse's horizontal and vertical radii, as fractions of the box's
  /// width and height.
  final Size radii;

  @override
  Matrix4 transform(Rect bounds, {TextDirection? textDirection}) {
    final side = bounds.shortestSide;
    if (side <= 0) return Matrix4.identity();
    final origin = center.withinRect(bounds);
    return Matrix4.identity()
      ..translateByDouble(origin.dx, origin.dy, 0, 1)
      ..scaleByDouble(radii.width * bounds.width / side,
          radii.height * bounds.height / side, 1, 1)
      ..translateByDouble(-origin.dx, -origin.dy, 0, 1);
  }
}

/// The like / dislike buttons for the playing song: two outlined circles. A
/// like floods its circle with the brand pink, a dislike with a quiet tint of
/// the text color.
class _RatingButtons extends StatelessWidget {
  const _RatingButtons({
    required this.likeStatus,
    required this.onLike,
    required this.onDislike,
  });

  /// 1 liked, -1 disliked, 0 neither (see [SongLikeService.getLikeStatus]).
  final int likeStatus;
  final VoidCallback onLike;
  final VoidCallback onDislike;

  @override
  Widget build(BuildContext context) {
    final onSurface = Theme.of(context).colorScheme.onSurface;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        _RatingButton(
          icon: Icons.thumb_up_outlined,
          activeIcon: Icons.thumb_up,
          label: 'Îmi place',
          isActive: likeStatus == 1,
          activeFill: AppColors.primary,
          activeForeground: Colors.white,
          onTap: onLike,
        ),
        // Each 48pt tap target pads its circle by 2, so the circles sit 10
        // apart.
        const SizedBox(width: 6),
        _RatingButton(
          icon: Icons.thumb_down_outlined,
          activeIcon: Icons.thumb_down,
          label: 'Nu-mi place',
          isActive: likeStatus == -1,
          activeFill: onSurface.withValues(alpha: 0.2),
          activeForeground: onSurface,
          onTap: onDislike,
        ),
      ],
    );
  }
}

/// One circle of [_RatingButtons]: a thin outline around a muted icon at
/// rest. Once chosen, [activeFill] floods the circle and the icon fills in
/// with a small pop.
class _RatingButton extends StatelessWidget {
  const _RatingButton({
    required this.icon,
    required this.activeIcon,
    required this.label,
    required this.isActive,
    required this.activeFill,
    required this.activeForeground,
    required this.onTap,
  });

  final IconData icon;
  final IconData activeIcon;
  final String label;
  final bool isActive;

  /// The circle's color once chosen; at rest it is see-through. The outline
  /// fades into it.
  final Color activeFill;

  /// The icon's color once chosen.
  final Color activeForeground;
  final VoidCallback onTap;

  /// Diameter of the visible circle; the padded tap target around it is 48.
  static const double _diameter = 44;

  @override
  Widget build(BuildContext context) {
    final onSurface = Theme.of(context).colorScheme.onSurface;
    final idleBorder = onSurface.withValues(alpha: 0.24);
    final idleForeground = onSurface.withValues(alpha: 0.8);

    return Semantics(
      button: true,
      toggled: isActive,
      label: label,
      onTap: onTap,
      excludeSemantics: true,
      // IconButton snaps between colors, so they are tweened here instead.
      child: TweenAnimationBuilder<double>(
        tween: Tween(end: isActive ? 1.0 : 0.0),
        duration: const Duration(milliseconds: 150),
        curve: Curves.easeInOut,
        builder: (context, t, child) => IconButton(
          onPressed: onTap,
          style: IconButton.styleFrom(
            fixedSize: const Size.square(_diameter),
            minimumSize: const Size.square(_diameter),
            padding: EdgeInsets.zero,
            iconSize: 20,
            visualDensity: VisualDensity.standard,
            tapTargetSize: MaterialTapTargetSize.padded,
            animationDuration: Duration.zero,
            shape: const CircleBorder(),
            backgroundColor: activeFill.withValues(alpha: activeFill.a * t),
            foregroundColor: Color.lerp(idleForeground, activeForeground, t),
            side: BorderSide(
              color: Color.lerp(idleBorder, activeFill, t)!,
              width: 1.5,
            ),
          ),
          icon: child!,
        ),
        child: AnimatedSwitcher(
          duration: const Duration(milliseconds: 250),
          // The filled icon pops in with a slight overshoot; the outline
          // just fades back.
          transitionBuilder: (child, animation) =>
              child.key == const ValueKey(true)
                  ? ScaleTransition(
                      scale: animation.drive(
                        CurveTween(curve: Curves.easeOutBack),
                      ),
                      child: child,
                    )
                  : FadeTransition(opacity: animation, child: child),
          child: Icon(
            isActive ? activeIcon : icon,
            key: ValueKey(isActive),
          ),
        ),
      ),
    );
  }
}

/// The small label under a player action's icon. Scales down rather than
/// wrapping when its share of the action row is too narrow.
/// The landscape action row: the actions an even gap apart from the start
/// of the column, the first one's label in line with the text above.
class _StartAlignedActions extends StatelessWidget {
  const _StartAlignedActions({required this.actions});

  final List<Widget> actions;

  /// Gap between two actions' tap targets; with their padding, about 40
  /// between the labels, so each is easy to hit on its own.
  static const double _gap = 20.0;

  /// The padding each action's tap target adds around its icon and label.
  static const double _targetPadding = 10.0;

  @override
  Widget build(BuildContext context) {
    return Transform.translate(
      offset: const Offset(-_targetPadding, 0),
      // Scales down rather than overflowing a narrow column.
      child: FittedBox(
        fit: BoxFit.scaleDown,
        alignment: AlignmentDirectional.centerStart,
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (final (i, action) in actions.indexed) ...[
              if (i > 0) const SizedBox(width: _gap),
              action,
            ],
          ],
        ),
      ),
    );
  }
}

class _ActionLabel extends StatelessWidget {
  const _ActionLabel(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 8.0),
      child: FittedBox(
        fit: BoxFit.scaleDown,
        child: Text(
          text,
          maxLines: 1,
          style: TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w500,
            color: Theme.of(context).textSecondary,
          ),
        ),
      ),
    );
  }
}
