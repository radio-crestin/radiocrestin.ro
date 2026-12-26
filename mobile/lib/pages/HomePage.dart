import 'dart:async';
import 'dart:developer' as developer;
import 'dart:io' show Platform;

import 'package:app_links/app_links.dart';
import 'package:audio_service/audio_service.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_sticky_header/flutter_sticky_header.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:radio_crestin/appAudioHandler.dart';
import 'package:radio_crestin/components/FullAudioPlayer.dart';
import 'package:radio_crestin/widgets/share_promotion_card.dart';
import 'package:radio_crestin/services/share_service.dart';
import 'package:radio_crestin/globals.dart' as globals;
import 'package:rxdart/rxdart.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sliding_up_panel2/sliding_up_panel2.dart';

import '../components/MiniAudioPlayer.dart';
import '../components/StationsList.dart';
import '../main.dart';
import '../queries/getStations.graphql.dart';
import '../services/home_display.dart';
import '../services/home_widget_service.dart';
import '../services/station_search_tracker.dart';
import '../services/launch_source_service.dart';
import '../services/network_service.dart';
import '../services/playlist_controller.dart';
import '../services/station_data_service.dart';
import '../services/station_retry.dart';
import '../services/station_sort_service.dart';
import '../widgets/bar_icon_button.dart';
import '../widgets/cast_button.dart';
import '../widgets/floating_sliver_header.dart';
import '../widgets/keyboard_free_media_query.dart';
import '../widgets/mini_player_bottom_inset.dart';
import '../widgets/announcement_card.dart';
import '../widgets/maintenance_notice.dart';
import '../widgets/promo_notification_card.dart';
import '../services/announcement_push.dart';
import '../services/autoplay_hold.dart';
import '../services/announcements_service.dart';
import '../services/home_promo_slot.dart';
import '../services/promo_notification_service.dart';
import '../services/announcement_actions.dart';
import '../services/stories_service.dart';
import 'package:url_launcher/url_launcher.dart' show LaunchMode;
import '../services/story.dart';
import '../services/story_deep_link.dart';
import '../widgets/announcement_form_sheet.dart';
import '../widgets/stories_bar.dart';
import '../widgets/bottom_toast.dart';
import 'AnnouncementPage.dart';
import 'StoryViewerPage.dart';
import '../services/analytics_service.dart';
import '../services/background_polling_policy.dart';
import '../types/Station.dart';
import '../utils.dart';
import '../utils/PositionRetainedScrollPhysics.dart';
import '../utils/romanian_count.dart';
import '../utils/station_search.dart';
import '../widgets/song_history_modal.dart';
import '../widgets/station_group_chip.dart';
import '../widgets/station_group_filter_sheet.dart';
import '../widgets/status_snackbar.dart';
import '../widgets/status_snackbar_controller.dart';
import '../widgets/station_reorder.dart';
import '../widgets/station_row_transition.dart';
import 'SettingsPage.dart';

class HomePage extends StatefulWidget {
  const HomePage({super.key});

  @override
  State<HomePage> createState() => _HomePageState();
}

class CustomPanelController extends PanelController {

  /// Whether the panel is expanded enough to show video / YouTube surfaces.
  /// Driven by the panel slide/open/close callbacks; the full player uses it to
  /// hide the inline YouTube iframe while collapsed (the webview stays mounted
  /// and playing — only its inline surface is hidden).
  final BehaviorSubject<bool> isExpandedSubject = BehaviorSubject.seeded(false);

  /// Threshold (0..1) above which the panel counts as expanded. Just below 1 so
  /// the video only appears at the very end of opening and hides the instant a
  /// close starts — no surface bleeds over the mini player during the slide.
  static const double expandedThreshold = 0.92;

  /// Updates [isExpandedSubject] from a panel position, deduping so a slide
  /// doesn't spam identical values every frame.
  void updateExpandedFromPosition(double position) {
    final expanded = position >= expandedThreshold;
    if (isExpandedSubject.value != expanded) {
      isExpandedSubject.add(expanded);
    }
  }
}

class HomePageState {
  final Station? currentStation;
  final List<Station> stations;
  final List<Query$GetStations$station_groups> stationGroups;
  final Query$GetStations$station_groups? selectedStationGroup;
  final List<String> favoriteSlugs;

  const HomePageState(
    this.currentStation,
    this.stations,
    this.stationGroups,
    this.selectedStationGroup,
    this.favoriteSlugs,
  );
}

class _HomePageState extends State<HomePage> with WidgetsBindingObserver {
  late StreamSubscription _sub;
  CustomPanelController slidingUpPanelController = CustomPanelController();

  final AppAudioHandler _audioHandler = getIt<AppAudioHandler>();
  final StationDataService _stationDataService = getIt<StationDataService>();
  final NetworkService _networkService = getIt<NetworkService>();
  final PlaylistController _playlistController = getIt<PlaylistController>();
  final AppLinks _appLinks = AppLinks();

  var autoPlayProcessed = false;

  /// The launch's autoplay waits for the app to show (see [playerAutoplay]).
  bool _autoplayWhenShown = false;

  /// The last deep link handled and when, to drop its duplicate delivery.
  ///
  /// app_links hands a cold-start link both to `getInitialLink()` and to the
  /// first `uriLinkStream` listener. Both sources stay subscribed because an
  /// engine started before the Activity attached can miss either one.
  String? _lastLink;
  DateTime? _lastLinkAt;
  static const _duplicateLinkWindow = Duration(seconds: 3);

  /// Whether the app went to the background (hidden/paused) since the last
  /// `resumed`, as opposed to a brief inactive moment (Control Center,
  /// notification shade, system dialog) where it stayed in the foreground.
  ///
  /// Starts true unless already resumed, so the first resume after a cold
  /// or pre-warmed (Android Auto) start still refreshes as before.
  bool _wasBackgrounded =
      WidgetsBinding.instance.lifecycleState != AppLifecycleState.resumed;

  Timer? _imageCachePruneTimer;
  final GlobalKey<SharePromotionCardState> _sharePromotionKey = GlobalKey();
  ShareLinkData? _shareLinkData;
  /// What the status snackbar says: offline, back online, a station error,
  /// a station just hidden.
  final StatusSnackbarController _statusSnackbar = StatusSnackbarController();

  /// The station last hidden from a list, for the snackbar's "Anulează".
  Station? _lastHidden;

  /// The category whose hidden stations the list shows in their places,
  /// dimmed: one chosen with all its stations hidden. They stay while it
  /// stays chosen, so adding one back leaves the others there to add.
  int? _hiddenShownInGroup;

  /// Plays a hidden station's rows out of both lists, and an undone one's
  /// back in.
  /// The section headers ("Favorite", the sort row), pinned at the top of
  /// the list while their section scrolls under them.
  static const double _sectionHeaderHeight = 60;

  /// The app bar's height at the default text size, all of which its
  /// buttons take touches across.
  static const double _appBarHeight = 54;

  /// The app bar (logo, title, search, settings) at the top of the list.
  final GlobalKey _appBarKey = GlobalKey();

  final StationRowTransitions _rowTransitions = StationRowTransitions();

  /// The listener's order of the favorites, which they arrange by holding
  /// a row of the Favorite section and moving it.
  late final StationReorder _favoriteReorder = StationReorder(
    onReorder: (order) {
      AnalyticsService.instance
          .capture('button_clicked', {'button_name': 'favorite_reorder'});
      unawaited(_stationDataService.setFavoriteOrder(order));
    },
  );

  /// Room at the end of the station list for the docked offline snackbar.
  final ValueNotifier<double> _statusListInset = ValueNotifier(0.0);

  /// Keeps the sort row in place while the chosen category changes, though
  /// the Favorite section above it hides or comes back.
  final SliverAnchor _sortRowAnchor = SliverAnchor();

  /// `NetworkService.isOffline`: no network, or no internet through it.
  bool _isOffline = false;
  StreamSubscription? _offlineSub;
  StreamSubscription? _networkSub;
  StreamSubscription? _connectionErrorSub;
  StreamSubscription? _playbackStateSub;
  StreamSubscription? _stationChangeSub;
  StreamSubscription? _videoKeySub;

  /// Identity of the video item for which the user explicitly collapsed the
  /// full player. While it matches the currently-starting video, auto-open is
  /// suppressed (they chose the mini player for THIS item). Cleared implicitly
  /// when a different video starts (a new key no longer matches).
  String? _suppressVideoAutoOpenKey;
  StreamSubscription? _customEventSub;
  final ValueNotifier<double> _panelSlide = ValueNotifier(0.0);
  StationSortOption _sortOption = StationSortOption.recommended;

  /// The promo card above the station list: one at a time.
  HomePromo? _homePromo;

  final AnnouncementsService _announcements = getIt<AnnouncementsService>();
  StreamSubscription<AnnouncementList>? _announcementsSub;

  final StoriesService _stories = getIt<StoriesService>();
  late List<StoryBubble> _storyBubbles = _stories.bubbles.value;
  StreamSubscription<List<StoryBubble>>? _storiesSub;

  /// Whether the story viewer is open (no story opens by itself then).
  bool _storyViewerOpen = false;

  /// Whether a link opened the app this launch: it came for that, so no
  /// story opens by itself over it.
  bool _openedByLink = false;

  /// The search text a story's call to action asked for (a song).
  String? _searchSeed;

  /// Settings' "Aranjare" and "Categorii" (see [HomeDisplay]).
  late HomeDisplay _display = _stationDataService.homeDisplay.value;
  StreamSubscription<HomeDisplay>? _displaySub;
  StreamSubscription<void>? _sortOrderSub;

  /// Whether the app bar is a search field: the list then shows only the
  /// stations whose names, or songs on now, match what the listener types
  /// into it.
  bool _searching = false;

  /// What the list is narrowed to: the search text, trimmed; empty shows
  /// the list as it is.
  String _query = '';

  /// Where the list was before it showed search results, to go back there
  /// once they're gone.
  double? _offsetBeforeResults;

  /// Puts the list at the top of the results, and back where it was.
  final ScrollPositionRequest _scrollRequest = ScrollPositionRequest();

  /// The search results as the songs on the stations change.
  final LiveSearchResults _liveResults = LiveSearchResults();

  /// Records what the listener searches for, and finds nothing for.
  late final StationSearchTracker _searchTracker = StationSearchTracker(
    source: 'mobile',
    countsFor: (query) {
      final found = searchStations(
        _stationDataService.getSortedStations(applyGroupFilter: false),
        query,
      );
      return (byName: found.byName.length, bySong: found.bySong.length);
    },
  );

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _sortOption = StationSortService.loadSavedSort();
    _displaySub = _stationDataService.homeDisplay.stream.listen(_onDisplay);
    // A new default order (PostHog's) while the listener has none.
    _sortOrderSub = _stationDataService.sortOrderChanged.stream
        .listen((_) => _onSortOrder());

    // AppLinks initialization (moved from constructor to avoid async work in constructor)
    _appLinks.getInitialLink().then((uri) {
      processIntentUri(uri);
    });
    _sub = _appLinks.uriLinkStream.listen((Uri? uri) {
      processIntentUri(uri);
    }, onError: (err) {
      developer.log("initialLink err:" + err.toString());
    });

    _listenToStatusSnackbarSources();
    // The card is ready before the first frame (loaded with the stations at
    // startup), so it shows with them instead of pushing them down later.
    // The station playing leads it with its own announcements.
    _announcements.leadWith(_audioHandler.currentStation.valueOrNull?.slug);
    final announcements = _announcements.announcements.value;
    if (announcements.items.isNotEmpty) {
      _homePromo = AnnouncementPromo(announcements);
    }
    _announcementsSub = _announcements.announcements
        .skip(1)
        .listen(_onAnnouncementsChanged);
    _storiesSub = _stories.bubbles.skip(1).listen((bubbles) {
      if (!mounted) return;
      setState(() => _storyBubbles = bubbles);
      _maybeAutoOpenStory();
    });

    // Listen for custom events from notification/Android Auto actions
    _customEventSub = _audioHandler.customEvent.listen((event) {
      if (!mounted) return;
      if (event is Map && event['action'] == 'showSongHistory') {
        final stationId = event['stationId'] as int?;
        final slug = event['stationSlug'] as String?;
        final thumbUrl = event['stationThumbnailUrl'] as String?;
        if (stationId != null && slug != null) {
          // Open full player panel, then show song history modal
          if (slidingUpPanelController.isAttached) {
            slidingUpPanelController.open();
          }
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (!mounted) return;
            SongHistoryModal.show(
              context,
              stationSlug: slug,
              stationThumbnailUrl: thumbUrl,
              playedCutoff: () =>
                  _stationDataService.playedCutoffFor(stationId),
            );
          });
        }
      }
    });

    // Opens the full player each time another video starts (a TV channel,
    // a video or YouTube playlist item; by a tap, next/previous, a playlist
    // advancing or a resume), so its picture is never left hidden behind the
    // mini player. Keyed on the video's identity, not a video-mode flag: going
    // from one TV channel to the next keeps the flag on.
    _videoKeySub = Rx.merge<Object?>([
      _audioHandler.isVideoMode,
      _audioHandler.currentStation,
      _playlistController.currentItem,
      _playlistController.isVideoContent,
      _playlistController.isYoutubeContent,
    ]).map((_) => _currentVideoKey()).distinct().listen(_maybeAutoOpenForVideo);

    // Defer non-critical work to after first frame
    WidgetsBinding.instance.addPostFrameCallback((_) {
      AnnouncementPush.attach(_announcements);
      _loadHomePromo();
      // Once the home screen has settled, a due story may open by itself.
      Timer(_storyAutoOpenDelay, _maybeAutoOpenStory);
      _loadShareLinkData();
      // Well after startup, when station data has loaded and the first
      // images are on screen.
      _imageCachePruneTimer =
          Timer(const Duration(seconds: 30), _pruneImageDiskCache);
    });
  }

  /// Feeds the status snackbar: the network, connection errors, playback
  /// and the current station.
  void _listenToStatusSnackbarSources() {
    _isOffline = _networkService.isOffline.value;
    _offlineSub = _networkService.isOffline.stream
        .listen((offline) => _isOffline = offline);
    _statusSnackbar.playIntent = _audioHandler.hasPlayIntent;
    _updateStatusSnackbarNetwork();
    // `status` tells no network from a network without internet, and
    // `isOnMobileData` which network that is: both shape the offline copy.
    _networkSub = Rx.merge([
      _networkService.status,
      _networkService.isOnMobileData,
    ]).listen((_) {
      if (!mounted) return;
      _statusSnackbar.playIntent = _audioHandler.hasPlayIntent;
      _updateStatusSnackbarNetwork();
    });

    _connectionErrorSub = _audioHandler.connectionError.listen((error) {
      if (!mounted) return;
      // Don't show stale errors when the app is backgrounded (e.g. CarPlay).
      if (WidgetsBinding.instance.lifecycleState !=
          AppLifecycleState.resumed) {
        return;
      }
      // The offline snackbar already says why, and playback resumes on its
      // own once the internet is back: never an error over it.
      if (_isOffline) return;
      final station = _audioHandler.currentStation.valueOrNull;
      final shown = _statusSnackbar.showStationError(
        stationTitle: station?.displayTitle ?? error.stationName,
        reason: error.reason,
        station: station,
      );
      if (shown) HapticFeedback.lightImpact();
    });

    _playbackStateSub = _audioHandler.playbackState.listen((state) {
      _statusSnackbar.updatePlayback(
        playIntent: _audioHandler.hasPlayIntent,
        playingReady: state.playing &&
            state.processingState == AudioProcessingState.ready,
      );
    });
    _stationChangeSub = _audioHandler.currentStation.stream.listen((station) {
      _statusSnackbar.updateCurrentStation(station?.id);
      _announcements.leadWith(station?.slug);
    });
  }

  void _updateStatusSnackbarNetwork() => _statusSnackbar.updateNetwork(
        _networkService.status.value,
        onMobileData: _networkService.isOnMobileData.value,
      );

  /// Retries the current station now (the station error's "Reîncearcă").
  Future<void> _retryCurrentStation() async {
    final station = _audioHandler.currentStation.valueOrNull;
    if (station == null) return;
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'connection_error_retry',
      'station_id': station.id,
      'station_slug': station.slug,
    });
    try {
      await retryStation(
        station,
        handler: _audioHandler,
        playlist: _playlistController,
      );
    } catch (e) {
      developer.log('Error retrying ${station.slug}: $e');
    }
  }

  /// Tells that [station] left the lists, with an undo.
  void _onStationHidden(Station station) {
    _lastHidden = station;
    _statusSnackbar.showStationHidden(station);
    // Search results leave the chosen category aside.
    if (_query.isEmpty) _growInHiddenAround(station);
  }

  /// Hiding the last station on show in the chosen category lists its
  /// hidden stations in their places: [station] dims where it is, and the
  /// others grow in around it.
  void _growInHiddenAround(Station station) {
    final group = _stationDataService.selectedStationGroup.value;
    if (group == null || group.id == _hiddenShownInGroup) return;
    final hidden = _stationDataService.hiddenStationSlugs.value.toSet();
    final inGroup = _stationDataService.getSortedGroupStationsWithHidden();
    if (inGroup.any((s) => !hidden.contains(s.slug))) return;
    for (final other in inGroup) {
      if (other.slug != station.slug) _rowTransitions.enter(other.slug);
    }
  }

  /// Whether [station] is hidden in the category whose hidden stations the
  /// list shows in their places.
  bool _isShownHidden(Station station) =>
      _hiddenShownInGroup != null &&
      _stationDataService.selectedStationGroup.value?.station_to_station_groups
              .any((link) => link.station_id == station.id) ==
          true;

  /// Adds back a hidden station listed in its place: its row lights up
  /// there. An undo still on show for it has nothing left to undo.
  void _showHiddenInPlace(Station station) {
    HapticFeedback.lightImpact();
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'station_unhide',
      'source': 'category',
      'station_id': station.id,
      'station_slug': station.slug,
    });
    if (_lastHidden?.slug == station.slug) {
      _lastHidden = null;
      _statusSnackbar.clearStationHidden();
    }
    unawaited(_audioHandler.unhideStation(station));
  }

  /// Shows the station last hidden again, back in its place among the
  /// favorites if it is one.
  void _undoHide() {
    final hidden = _lastHidden;
    if (hidden == null) return;
    _lastHidden = null;
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'station_unhide',
      'source': 'undo',
      'station_id': hidden.id,
      'station_slug': hidden.slug,
    });
    // Before the lists get it back, so its rows grow in; one listed in its
    // place lights up there instead.
    if (!_isShownHidden(hidden)) _rowTransitions.enter(hidden.slug);
    unawaited(_audioHandler.unhideStation(hidden));
  }

  void _pruneImageDiskCache() {
    final stations = _stationDataService.stations.value;
    // Without the station list, logos cannot be told apart from song art;
    // skip and try again next launch rather than risk deleting them.
    if (stations.isEmpty) return;
    Utils.pruneImageDiskCache(
      keepUrls: Utils.stationLogoUrls(stations.map((s) => s.rawStationData)),
    );
  }

  /// The identity of the currently-playing video content, or null when none.
  /// Playlist video items are keyed by item id; TV channels by station slug.
  String? _currentVideoKey() {
    if (_playlistController.isActive &&
        (_playlistController.isVideoContent.value ||
            _playlistController.isYoutubeContent.value)) {
      final id = _playlistController.currentItem.value?.id;
      return id == null ? null : 'pl-$id';
    }
    if (_audioHandler.isVideoModeActive) {
      final slug = _audioHandler.currentStation.valueOrNull?.slug;
      return slug == null ? null : 'tv-$slug';
    }
    return null;
  }

  /// Opens the full player for the video [key] that just started, unless
  /// the user already collapsed the panel for this exact video.
  void _maybeAutoOpenForVideo(String? key) {
    if (key == null || !mounted) return;
    if (key == _suppressVideoAutoOpenKey) return; // user chose the mini player
    final panel = slidingUpPanelController;
    if (panel.isAttached && panel.isPanelClosed) {
      panel.open();
    }
  }

  Future<void> _handleRefresh() async {
    try {
      await Future.wait([
        _stationDataService.refreshStations(),
        _announcements.refresh(),
        _loadHomePromo(),
        _loadShareLinkData(),
      ]).timeout(const Duration(seconds: 3));

      // Refresh share promotion card if it's visible
      if (_homePromo
          case NotificationPromo(
            notification: PromoNotification(kind: PromoKind.share)
          )) {
        _sharePromotionKey.currentState?.refreshShareLink();
      }
    } catch (e) {
      developer.log('Error refreshing: $e');
    }
  }

  Future<void> _loadHomePromo() async {
    final promo = await HomePromoSlot(getIt<SharedPreferences>())
        .current(
          announcements: _announcements.announcements.value,
          shareFromApi: _announcements.offersShare,
        );
    if (!mounted) return;
    // Announcements that arrived meanwhile keep the slot.
    final announcements = _announcements.announcements.value;
    setState(() => _homePromo = announcements.items.isEmpty
        ? promo
        : AnnouncementPromo(announcements));
  }

  /// Puts the announcements in the slot, or frees it once the last one
  /// was closed.
  void _onAnnouncementsChanged(AnnouncementList announcements) {
    if (!mounted) return;
    final shown = _homePromo;
    if (announcements.items.isNotEmpty) {
      setState(() => _homePromo = AnnouncementPromo(announcements));
    } else if (shown is AnnouncementPromo) {
      setState(() => _homePromo = null);
      unawaited(HomePromoSlot(getIt<SharedPreferences>()).close(shown));
    }
  }

  /// How long the home screen shows before a story opens by itself.
  static const _storyAutoOpenDelay = Duration(milliseconds: 1500);

  /// Opens the viewer at bubble [index] of the bar.
  void _openStoryBubble(int index, Rect from) {
    AnalyticsService.instance
        .capture('button_clicked', {'button_name': 'story_bubble'});
    unawaited(_openStories(
      [for (final bubble in _storyBubbles) bubble.story],
      index,
      from: from,
    ));
  }

  /// Opens the story [slug] a link named, alone in the viewer; tells the
  /// listener when it is gone.
  Future<void> _openStoryFromLink(String slug) async {
    final story = await _stories.find(slug);
    if (!mounted) return;
    if (story == null) {
      showBottomToast(
        context,
        title: 'Povestea nu mai este disponibilă',
        message: 'A expirat sau a fost ștearsă.',
        icon: Icons.auto_stories_outlined,
        isError: true,
      );
      return;
    }
    // The home screen may still be opening (a link that launched the app).
    await WidgetsBinding.instance.endOfFrame;
    if (mounted) await _openStories([story], 0);
  }

  /// Opens a due story by itself, per its display rules, when nothing
  /// else has the listener's attention: no link opened the app, no viewer,
  /// player, search or other page is open, and the last card or story
  /// closed long enough ago ([HomePromoSlot.allowsStoryPopup]).
  void _maybeAutoOpenStory() {
    if (!mounted || _storyViewerOpen || _openedByLink || _searching) return;
    if (ModalRoute.of(context)?.isCurrent != true) return;
    final panel = slidingUpPanelController;
    if (panel.isAttached && !panel.isPanelClosed) return;
    if (!HomePromoSlot(getIt<SharedPreferences>()).allowsStoryPopup) return;
    final story = _stories.autoOpenCandidate();
    if (story == null) return;
    unawaited(_openStories([story], 0, autoOpened: true));
  }

  Future<void> _openStories(
    List<Story> stories,
    int index, {
    bool autoOpened = false,
    Rect? from,
  }) async {
    if (_storyViewerOpen || stories.isEmpty) return;
    _storyViewerOpen = true;
    final target = await StoryViewerPage.open(
      context,
      stories: stories,
      initialStory: index,
      autoOpened: autoOpened,
      from: from,
    );
    _storyViewerOpen = false;
    if (autoOpened) {
      await HomePromoSlot(getIt<SharedPreferences>()).storyPopupClosed();
    }
    if (target != null && mounted) await _openFromStory(target);
  }

  /// Opens the page of the app a story's call to action asked for, once
  /// the viewer has closed.
  Future<void> _openFromStory(StoryCtaTarget target) async {
    final opened = switch (target.route) {
      StoryInAppRoute.station => _playStoryStation(target.slug),
      StoryInAppRoute.song => _openStorySong(target),
      StoryInAppRoute.announcement => _openStoryAnnouncement(target.slug),
      StoryInAppRoute.settings => _openStorySettings(),
      StoryInAppRoute.form => _openStoryForm(target.slug),
      StoryInAppRoute.share || null => Future.value(false),
    };
    if (await opened) return;
    final fallback = target.fallbackUrl;
    if (fallback != null) {
      await AnnouncementActions.openLink(
          fallback, LaunchMode.externalApplication);
    }
  }

  /// Plays the station [slug] and opens the full player.
  Future<bool> _playStoryStation(String? slug) async {
    if (slug == null) return false;
    final station = await AnnouncementActions.findStation(slug);
    if (station == null || !mounted) return false;
    unawaited(_audioHandler.playStation(station, fromFavorites: false));
    if (slidingUpPanelController.isAttached) {
      unawaited(slidingUpPanelController.open());
    }
    return true;
  }

  /// A song: the station it plays on, else the stations whose songs
  /// match it (the home search).
  Future<bool> _openStorySong(StoryCtaTarget target) async {
    if (await _playStoryStation(target.stationSlug)) return true;
    final title = target.songTitle;
    if (title == null || !mounted) return false;
    setState(() {
      _searchSeed = title;
      _searching = true;
    });
    _search(title);
    return true;
  }

  Future<bool> _openStoryAnnouncement(String? slug) async {
    if (slug == null) return false;
    final item = await _announcements.fetch(slug);
    if (item == null || item.page == null || !mounted) return false;
    unawaited(Navigator.of(context).push(AnnouncementPage.route(item)));
    return true;
  }

  Future<bool> _openStorySettings() async {
    SettingsPage.show(context, shareLinkData: _shareLinkData);
    return true;
  }

  Future<bool> _openStoryForm(String? slug) async {
    if (slug == null) return false;
    unawaited(AnnouncementFormSheet.show(
      context,
      formSlug: slug,
      announcementSlug: 'story',
    ));
    return true;
  }

  Future<void> _closeHomePromo() async {
    final promo = _homePromo;
    if (promo == null) return;
    setState(() => _homePromo = null);
    await HomePromoSlot(getIt<SharedPreferences>()).close(promo);
  }

  Future<void> _loadShareLinkData() async {
    try {
      final shareService = ShareService(_audioHandler.graphqlClient);
      final data = await shareService.getShareLink(globals.deviceId);
      
      if (mounted) {
        setState(() {
          _shareLinkData = data;
        });
      }
    } catch (e) {
      developer.log('Error loading share link: $e');
    }
  }

  void _checkPendingSongHistory() {
    final prefs = getIt<SharedPreferences>();
    final slug = prefs.getString('pending_song_history');
    if (slug == null) return;
    prefs.remove('pending_song_history');
    final station = _audioHandler.currentStation.valueOrNull;
    if (station == null || station.slug != slug) return;
    if (slidingUpPanelController.isAttached) {
      slidingUpPanelController.open();
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      SongHistoryModal.show(
        context,
        stationSlug: station.slug,
        stationThumbnailUrl: station.thumbnailUrl,
        playedCutoff: () => _stationDataService.playedCutoffFor(station.id),
      );
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _sub.cancel();
    _offlineSub?.cancel();
    _networkSub?.cancel();
    _connectionErrorSub?.cancel();
    _playbackStateSub?.cancel();
    _stationChangeSub?.cancel();
    _videoKeySub?.cancel();
    _customEventSub?.cancel();
    _imageCachePruneTimer?.cancel();
    _announcementsSub?.cancel();
    _storiesSub?.cancel();
    _displaySub?.cancel();
    _sortOrderSub?.cancel();
    _statusSnackbar.dispose();
    _statusListInset.dispose();
    _rowTransitions.dispose();
    _favoriteReorder.dispose();
    _panelSlide.dispose();
    _searchTracker.dispose();
    super.dispose();
  }

  /// The station list's scroll position, once it is laid out.
  ScrollPosition? get _listPosition {
    final appBar = _appBarKey.currentContext;
    return appBar == null ? null : Scrollable.maybeOf(appBar)?.position;
  }

  /// Turns the app bar into the search field, which takes the keyboard.
  void _startSearch() {
    AnalyticsService.instance
        .capture('button_clicked', {'button_name': 'search'});
    setState(() {
      _searchSeed = null;
      _searching = true;
    });
  }

  /// Narrows the list to the stations whose names or songs match [text].
  /// Results start at the top; once there are none, the list is back
  /// where it was.
  void _search(String text) {
    final query = text.trim();
    if (query == _query) return;
    _searchTracker.queryChanged(query);
    // A row on its way out of the old results may be among the new ones,
    // or in the whole list.
    for (final slug in _liveResults.leaving) {
      _rowTransitions.stay(slug);
    }
    _liveResults.clear();
    final position = _listPosition;
    if (position != null && position.hasPixels) {
      if (_query.isEmpty) _offsetBeforeResults = position.pixels;
      _scrollRequest.request(
        position,
        query.isEmpty ? _offsetBeforeResults ?? 0 : 0,
      );
    }
    if (query.isEmpty) _offsetBeforeResults = null;
    setState(() => _query = query);
  }

  /// The search's cancel button or Back.
  void _endSearch() {
    AnalyticsService.instance
        .capture('button_clicked', {'button_name': 'search_cancel'});
    _closeSearch();
  }

  /// Gives the app bar back, and the whole list where it was.
  void _closeSearch() {
    _closeKeyboard();
    _search('');
    setState(() {
      _searching = false;
      _searchSeed = null;
    });
  }

  /// Takes the keyboard away from the search field.
  void _closeKeyboard() => FocusManager.instance.primaryFocus?.unfocus();

  /// A station tapped while searching starts playing, and the search ends:
  /// the app bar and the whole list come back.
  void _onSearchResultTap(Station station) {
    if (_query.isNotEmpty) _reportSearchResultTap(station);
    _closeSearch();
  }

  void _reportSearchResultTap(Station station) {
    _searchTracker.flush();
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'search_result_tap',
      'search_query': _query,
      'station_id': station.id,
      'station_slug': station.slug,
      'matched_by': stationTitleMatch(station.displayTitle, _query) != null
          ? 'name'
          : 'song',
    });
  }

  /// What the search lists for [query]: the stations whose names match it,
  /// then the ones whose songs do. A station whose song stops matching
  /// plays its row out, and one whose new song matches grows in.
  List<Station> _searchResultsFor(String query) {
    final listed =
        _stationDataService.getSortedStations(applyGroupFilter: false);
    final found = searchStations(listed, query);
    final update = _liveResults.update(
      query,
      [...found.byName, ...found.bySong],
      <String>{for (final station in listed) station.slug},
    );
    _playSearchChanges(update);
    return update.shown;
  }

  /// Grows in the rows of the stations new to the search results, and
  /// plays out the rows of the ones leaving them.
  void _playSearchChanges(SearchResultsUpdate update) {
    if (update.arriving.isEmpty && update.leaving.isEmpty) return;
    // Before their rows are built, which grow in as they come.
    for (final slug in update.arriving) {
      _rowTransitions.enter(slug);
    }
    // The leaving rows are told once built, outside the build.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      for (final slug in update.arriving) {
        // Out of view: it would grow in only once scrolled to.
        if (!_rowTransitions.hasRows(slug)) _rowTransitions.entered(slug);
      }
      for (final slug in update.leaving) {
        _rowTransitions.leave(
          slug,
          () {
            if (_liveResults.left(slug) && mounted) setState(() {});
          },
          hiding: false,
        );
      }
    });
  }

  /// How much of the app bar shows at the top of the list: all of it at the
  /// start or once the list scrolls back, none once it scrolls on.
  double _appBarExtentInView() {
    final appBar = _appBarKey.currentContext;
    final box = appBar?.findRenderObject();
    final viewport = appBar == null
        ? null
        : Scrollable.maybeOf(appBar)?.context.findRenderObject();
    if (box is! RenderBox || !box.hasSize || viewport is! RenderBox) {
      return 0;
    }
    final bottom = box
        .localToGlobal(Offset(0, box.size.height), ancestor: viewport)
        .dy;
    return bottom.clamp(0.0, box.size.height);
  }

  void _showSortOptions(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    showModalBottomSheet(
      context: context,
      backgroundColor: isDark ? const Color(0xFF1E1E1E) : Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      builder: (context) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                // Drag handle
                Container(
                  width: 36,
                  height: 4,
                  margin: const EdgeInsets.only(bottom: 8),
                  decoration: BoxDecoration(
                    color: isDark ? Colors.white24 : Colors.black12,
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
                ...StationSortOption.values.map((option) {
                  final isSelected = option == _sortOption;
                  return ListTile(
                    leading: Icon(
                      StationSortLabels.icons[option],
                      size: 20,
                      color: option == StationSortOption.recommended
                          ? const Color(0xFFF59E0B)
                          : isSelected
                              ? Theme.of(context).colorScheme.primary
                              : Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                    title: Text(
                      StationSortLabels.labels[option] ?? '',
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: isSelected ? FontWeight.w600 : FontWeight.w400,
                        color: isSelected
                            ? Theme.of(context).colorScheme.primary
                            : Theme.of(context).colorScheme.onSurface,
                      ),
                    ),
                    trailing: isSelected
                        ? Icon(Icons.check_rounded, size: 20, color: Theme.of(context).colorScheme.primary)
                        : null,
                    onTap: () {
                      AnalyticsService.instance.capture('button_clicked', {'button_name': 'sort_option', 'sort_option': option.name});
                      setState(() {
                        _sortOption = option;
                      });
                      StationSortService.saveSortOption(option);
                      _stationDataService.invalidateSortCache();
                      Navigator.pop(context);
                    },
                  );
                }),
              ],
            ),
          ),
        );
      },
    );
  }

  /// Takes Settings' new [display]. A chosen category it hides is let go,
  /// so the list doesn't stay narrowed to a category no longer offered.
  void _onSortOrder() {
    final option = StationSortService.loadSavedSort();
    if (mounted && option != _sortOption) {
      setState(() => _sortOption = option);
    }
  }

  void _onDisplay(HomeDisplay display) {
    if (!mounted) return;
    final group = _stationDataService.selectedStationGroup.value;
    if (group != null &&
        !display.showsCategory(HomeDisplay.groupKey(group.slug))) {
      _stationDataService.selectedStationGroup.add(null);
    }
    setState(() => _display = display);
  }

  /// The categories the filter offers: not the ones Settings hides.
  List<Query$GetStations$station_groups> _offeredGroups(
    List<Query$GetStations$station_groups> groups,
  ) => [
        for (final group in groups)
          if (_display.showsCategory(HomeDisplay.groupKey(group.slug))) group,
      ];

  void _showFilterOptions(
    BuildContext context,
    List<Query$GetStations$station_groups> stationGroups,
    Query$GetStations$station_groups? selectedGroup,
  ) {
    StationGroupFilterSheet.show(
      context,
      groups: _offeredGroups(stationGroups),
      // Counts what the lists show: hidden stations aside.
      stations: _stationDataService.visibleStations,
      selected: selectedGroup,
      onSelected: (group) {
        AnalyticsService.instance.capture('button_clicked', {
          'button_name': 'filter',
          'filter_group': group?.name ?? 'all',
          if (group != null) 'filter_group_id': group.id,
        });
        _sortRowAnchor.hold();
        setState(() {
          _stationDataService.selectedStationGroup.add(group);
        });
      },
    );
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) async {
    // Mirror every transition into the audio diagnostic ring buffer so a
    // hiccup that lines up with a screen-lock / foreground-resume is visible
    // to the user when they share the diagnostic.
    _audioHandler.recordLifecycleTransition(state.name);
    // Drive the video↔audio handoff and playlist-sync suspend/resume.
    _audioHandler.onAppLifecycleChanged(state);
    if (state == AppLifecycleState.hidden ||
        state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached) {
      _wasBackgrounded = true;
    }
    if (state == AppLifecycleState.resumed) {
      _autoplayOnceShown();
      // App returned to foreground — check if audio stream was lost in background
      _audioHandler.reconnectIfNeeded(trigger: ReconnectTrigger.lifecycleResumed);
      // Check for pending song history action (from notification button tap)
      _checkPendingSongHistory();
      if (_wasBackgrounded) {
        _wasBackgrounded = false;
        // Full refresh + resume polling (picks up all changes while backgrounded)
        _stationDataService.onAppResumed();
        // iOS-only: warm resume mirrors cold start. The platform exposes no
        // way to tell "user tapped icon" from "user tapped app-switcher card",
        // so we treat every foreground as "user wants playback" when the
        // setting is on. Android does not need this because the launcher-icon
        // signal is available at process start (FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY).
        if (Platform.isIOS) {
          _resumeAutoplayIfNeeded();
        }
      } else {
        // Only an inactive blip (Control Center, notification shade, system
        // dialog): the app never left the screen, so no full refresh, and
        // no autoplay that would undo a pause made from Control Center.
        // Restart the periodic timer only, in case an idle pause stopped it.
        _stationDataService.resumePolling();
      }
    } else if (state == AppLifecycleState.paused) {
      // App went to background — keep polling if car or cast is connected
      // (user sees metadata on car/cast screen). During casting, player.playing
      // is false (playback is on Cast device), so we must check isCasting too.
      final pause = BackgroundPollingPolicy.shouldPause(
        carConnected: _audioHandler.isCarConnected,
        casting: _audioHandler.isCasting,
        onMobileData: _networkService.isOnMobileData.value,
        playing: _audioHandler.player.playing,
      );
      if (pause) _stationDataService.pausePolling();
    } else if (state == AppLifecycleState.detached) {
      // Flush listening session and analytics before the app is terminated
      AnalyticsService.instance.endListening(reason: 'app_killed');
      AnalyticsService.instance.flush();
      // Stop the audio service when app is being terminated,
      // but keep it alive if CarPlay/Android Auto is connected.
      if (!_audioHandler.isCarConnected) {
        try {
          await _audioHandler.stop();
        } catch (e) {
          developer.log('Error stopping audio service on detach: $e');
        }
      }
    }
  }

  /// Created once: a stream built inside `build` would make the
  /// StreamBuilder cancel and resubscribe all seven sources (and rebuild the
  /// whole page again on their replay) on every HomePage rebuild.
  late final Stream<HomePageState> _homeState = Rx.combineLatest6<
      Station?,
      List<Station>,
      List<Station>,
      List<Query$GetStations$station_groups>,
      Query$GetStations$station_groups?,
      List<String>,
      HomePageState>(
    _audioHandler.currentStation.stream,
    _stationDataService.stations.stream,
    // Only rebuilds the page: it reads the list sorted, see build().
    _stationDataService.filteredStations.stream,
    _stationDataService.stationGroups,
    _stationDataService.selectedStationGroup.stream,
    _stationDataService.favoriteStationSlugs.stream,
    (currentStation, stations, _, stationGroups, selectedStationGroup,
            favoriteSlugs) =>
        HomePageState(currentStation, stations, stationGroups,
            selectedStationGroup, favoriteSlugs),
  );

  @override
  Widget build(BuildContext context) {
    // The keyboard would only move the list under the search field.
    return KeyboardFreeMediaQuery(
      child: PopScope(
        // BACK ends a search before it leaves the app.
        canPop: !_searching,
        onPopInvokedWithResult: (didPop, _) {
          if (!didPop && _searching) _endSearch();
        },
        child: Builder(builder: _buildPage),
      ),
    );
  }

  Widget _buildPage(BuildContext context) {
    // Depend on size and padding only: the full MediaQuery would also
    // rebuild the page whenever anything else in it changes.
    final panelMaxHeight = MediaQuery.sizeOf(context).height * .9;
    final bottomPadding = MediaQuery.paddingOf(context).bottom;
    // The panel reaches the screen's bottom edge, so the player's backdrop
    // slides up from it unbroken; the mini player and the full player's
    // content keep this far above it.
    final panelBottomInset = Platform.isIOS ? 12.0 : bottomPadding;
    final panelMinHeight = kMiniPlayerCollapsedHeight + panelBottomInset;

    return Scaffold(
      backgroundColor: Theme.of(context).scaffoldBackgroundColor,
      body: StreamBuilder<HomePageState>(
          stream: _homeState,
          builder: (context, snapshot) {
            final currentStation = snapshot.data?.currentStation;
            final stations = snapshot.data?.stations ?? [];
            final stationGroups = snapshot.data?.stationGroups ?? [];
            final selectedStationGroup = snapshot.data?.selectedStationGroup;
            final favoriteSlugs = snapshot.data?.favoriteSlugs ?? [];

            // Apply sorting to filtered stations (cached — stable during session)
            final filteredStations = _stationDataService.getSortedStations();

            // A category with all its stations hidden lists them in their
            // places, dimmed, rather than nothing; see _hiddenShownInGroup.
            final groupWithHidden = selectedStationGroup == null
                ? const <Station>[]
                : _stationDataService.getSortedGroupStationsWithHidden();
            if (selectedStationGroup?.id != _hiddenShownInGroup) {
              _hiddenShownInGroup = null;
            }
            if (selectedStationGroup != null &&
                filteredStations.isEmpty &&
                groupWithHidden.isNotEmpty) {
              _hiddenShownInGroup = selectedStationGroup.id;
            }
            final showsHidden = _hiddenShownInGroup != null;
            final hiddenSlugs =
                _stationDataService.hiddenStationSlugs.value.toSet();
            final listedStations =
                showsHidden ? groupWithHidden : filteredStations;

            // Favorites are also kept in the full list below, so liking a
            // station doesn't make it vanish from where the user found it,
            // and the list matches the next/previous order. While a category
            // is chosen the Favorite section hides: its favorites are in the
            // category's list already, and the rest would only push it down.
            // They come in the listener's order, which they can rearrange.
            //
            // Search results come from every category: a station missing
            // from the chosen one is still the one the listener means. The
            // Favorite section hides then too: the results hold the
            // favorites that match, and would list them twice.
            final query = _query;
            final searchResults =
                query.isEmpty ? null : _searchResultsFor(query);
            // Settings' "Categorii": the Favorite section and the list of
            // every station each show as their category does, and the
            // category filter while the list offers categories.
            final display = _display;
            final showsFavorites =
                display.showsCategory(HomeDisplay.favoritesKey);
            final onlyFavorites =
                display.categories == HomeCategories.favoritesOnly;
            final offersCategories =
                display.categories == HomeCategories.all ||
                    display.categories == HomeCategories.hideSome;
            final tiles = display.layout == HomeLayout.grid;
            final favoriteStations = searchResults != null ||
                    selectedStationGroup != null ||
                    !showsFavorites
                ? const <Station>[]
                : _stationDataService.favoritesIn(filteredStations);
            final showsNoFavorites = searchResults == null &&
                display.showsNoFavorites(favoriteStations.length);
            final hasMiniPlayer = currentStation != null && stations.isNotEmpty;
            // A favorite moved by hand stays clear of the app bar while it
            // shows, of the pinned "Favorite" header and of the mini player.
            _favoriteReorder.coveredEdges = () => EdgeInsets.only(
              top: _appBarExtentInView() + _sectionHeaderHeight,
              bottom: hasMiniPlayer ? panelMinHeight : 0,
            );

            return Stack(
              children: [
              SlidingUpPanel(
              maxHeight: panelMaxHeight,
              minHeight: panelMinHeight,
              backdropEnabled: true,
              backdropTapClosesPanel: true,
              boxShadow: const [],
              // The players paint their own backgrounds; the sheet shows only
              // until the mini player has a station, at start. The package's
              // white flashed there in the dark theme.
              color: Theme.of(context).scaffoldBackgroundColor,
              controller: slidingUpPanelController,
              onPanelSlide: (position) {
                _panelSlide.value = position;
                // Drive the YouTube inline-surface visibility off the live
                // position so it hides the instant a close starts (no bleed
                // over the mini player during the slide).
                slidingUpPanelController.updateExpandedFromPosition(position);
              },
              onPanelOpened: () {
                slidingUpPanelController.isExpandedSubject.add(true);
                // The playlist track list is only visible while the full player
                // is open — start the 5s live reconcile so item add/remove is
                // reflected, but only for playlist stations.
                if (_audioHandler.currentStation.valueOrNull?.isPlaylist ??
                    false) {
                  _playlistController.startLiveSync();
                }
                // The mirror of the rebuild in onPanelClosed: the collapsed
                // mini player, faded out but still the top 96px of the panel,
                // keeps taking touches until a rebuild turns its IgnorePointer
                // on. Without this, taps on the full player's cast button hit
                // the invisible mini player until something else rebuilds the
                // page.
                if (mounted) setState(() {});
              },
              onPanelClosed: () {
                slidingUpPanelController.isExpandedSubject.add(false);
                // If video is playing as the panel collapses, remember this item
                // so we don't auto-reopen the full player for it — the user
                // deliberately chose the mini player. A different video later
                // has a different key and will auto-open again.
                _suppressVideoAutoOpenKey = _currentVideoKey();
                // Panel hidden — stop the playlist live reconcile (playback
                // continues; the list just isn't on screen). Harmless no-op for
                // non-playlist stations.
                _playlistController.stopLiveSync();
                // SlidingUpPanel2 wraps the collapsed widget in IgnorePointer
                // inside an AnimatedBuilder child, which is only rebuilt on
                // parent rebuilds — not during animation frames. If the widget
                // tree was last built while the panel was open, IgnorePointer
                // stays ignoring=true even after close. Force a rebuild here
                // so the mini player becomes tappable again.
                if (mounted) setState(() {});
              },
              borderRadius: const BorderRadius.only(
                topLeft: Radius.circular(16.0),
                topRight: Radius.circular(16.0),
              ),
              body: ClipRect(
                clipper: _AbovePanelClipper(
                  slide: _panelSlide,
                  minHeight: panelMinHeight,
                  maxHeight: panelMaxHeight,
                ),
                child: SafeArea(
                bottom: false,
                child: StatusSnackbarScrollListener(
                      controller: _statusSnackbar,
                      child: RefreshIndicator(
                        onRefresh: _handleRefresh,
                        color: Theme.of(context).primaryColor,
                        child: RawScrollbar(
                        padding: const EdgeInsets.only(
                            top: _appBarHeight + _sectionHeaderHeight),
                        thumbColor: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.35),
                        radius: const Radius.circular(8),
                        thickness: 4,
                        child: CustomScrollView(
                          physics: PositionRetainedScrollPhysics(anchor: _sortRowAnchor, rows: _rowTransitions.scrollAnchor, request: _scrollRequest).applyTo(const AlwaysScrollableScrollPhysics()),
                          // Scrolling the search results makes way for all
                          // of them. Always on: switching it wraps the list
                          // in a new widget, which starts it at the top.
                          keyboardDismissBehavior:
                              ScrollViewKeyboardDismissBehavior.onDrag,
                          cacheExtent: 300.0,
                          slivers: <Widget>[
                          // Hides as the user scrolls on, and comes back over
                          // the list as soon as they scroll back; stays while
                          // it is the search field.
                          FloatingSliverHeader(
                            pinned: _searching,
                            child: Container(
                              key: _appBarKey,
                              color: Theme.of(context).scaffoldBackgroundColor,
                              // Right inset matches the filter row below, so the
                              // icon glyphs line up with the 16px content gutter.
                              // The buttons fill the bar's height, so a touch
                              // anywhere above or below an icon counts.
                              padding: const EdgeInsets.only(left: 16, right: 2),
                              constraints: const BoxConstraints(
                                minHeight: _appBarHeight,
                              ),
                              child: AnimatedSwitcher(
                                duration: const Duration(milliseconds: 200),
                                switchInCurve: Curves.easeInOut,
                                switchOutCurve: Curves.easeInOut,
                                child: _searching
                                    ? _HomeSearchBar(
                                        key: const ValueKey('search'),
                                        initialText: _searchSeed,
                                        onChanged: _search,
                                        onCancel: _endSearch,
                                      )
                                    : Row(
                                key: const ValueKey('app-bar'),
                                children: [
                                  const Image(
                                    image: AssetImage('assets/icons/ic_logo_filled.png'),
                                    width: 40,
                                  ),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    child: Text(
                                      "Radio Creștin",
                                      style: GoogleFonts.nunito(
                                        fontSize: 22,
                                        fontWeight: FontWeight.w800,
                                        letterSpacing: 0.3,
                                      ),
                                    ),
                                  ),
                                  const SizedBox(width: 4),
                                  const CastButton(height: _appBarHeight),
                                  BarIconButton(
                                    icon: Icons.search_rounded,
                                    tooltip: 'Caută posturi sau melodii',
                                    height: _appBarHeight,
                                    onPressed: _startSearch,
                                  ),
                                  BarIconButton(
                                    icon: Icons.settings_outlined,
                                    tooltip: 'Setări',
                                    height: _appBarHeight,
                                    onPressed: () {
                                      AnalyticsService.instance.capture('button_clicked', {'button_name': 'settings'});
                                      SettingsPage.show(context, shareLinkData: _shareLinkData);
                                    },
                                  ),
                                ],
                              ),
                              ),
                            ),
                          ),
                          // Search results come first.
                          if (searchResults == null)
                            const SliverToBoxAdapter(
                              child: MaintenanceNoticeSlot(
                                // As wide as the station cards under it.
                                margin: EdgeInsets.fromLTRB(
                                  StationsList.cardSideInset,
                                  12,
                                  StationsList.cardSideInset,
                                  4,
                                ),
                              ),
                            ),
                          if (searchResults == null)
                            SliverToBoxAdapter(
                              child: StoriesBar(
                                bubbles: _storyBubbles,
                                onOpen: _openStoryBubble,
                              ),
                            ),
                          if (searchResults == null)
                            SliverToBoxAdapter(
                              child: _AnnouncementSlot(
                                promo: _homePromo,
                                service: _announcements,
                              ),
                            ),
                          if (_homePromo
                              case NotificationPromo(:final notification)
                              when searchResults == null)
                            SliverToBoxAdapter(
                              child: switch (notification.kind) {
                                PromoKind.car => PromoNotificationCard(
                                    notification: notification,
                                    onDismiss: _closeHomePromo,
                                  ),
                                PromoKind.share => SharePromotionCard(
                                    key: _sharePromotionKey,
                                    client: _audioHandler.graphqlClient,
                                    fallbackTitle: notification.title,
                                    fallbackMessage: notification.message,
                                    currentStationSlug: currentStation?.slug,
                                    currentStationName: currentStation?.title,
                                    onClose: _closeHomePromo,
                                  ),
                              },
                            ),
                          if (favoriteStations.isNotEmpty)
                            SliverStickyHeader(
                              header: Container(
                                height: _sectionHeaderHeight,
                                color: Theme.of(context).scaffoldBackgroundColor,
                                padding: const EdgeInsets.symmetric(horizontal: 16.0),
                                alignment: Alignment.centerLeft,
                                child: Text(
                                  'Favorite',
                                  style: TextStyle(
                                      fontSize: 18, fontWeight: FontWeight.w600, color: Theme.of(context).colorScheme.onSurface),
                                ),
                              ),
                              sliver: SliverPadding(
                                  padding: const EdgeInsets.only(bottom: 20.0),
                                  sliver: StationsList(
                                    stations: favoriteStations,
                                    currentStation: currentStation,
                                    audioHandler: _audioHandler,
                                    panelController: slidingUpPanelController,
                                    favoriteSlugs: favoriteSlugs,
                                    isFavoritesList: true,
                                    onStationHidden: _onStationHidden,
                                    rowTransitions: _rowTransitions,
                                    reorder: _favoriteReorder,
                                    tiles: tiles,
                                    onStationTap:
                                        _searching ? _onSearchResultTap : null,
                                  )),
                            ),
                          if (searchResults != null)
                            _SearchResults(
                              query: query,
                              list: StationsList(
                                stations: searchResults,
                                currentStation: currentStation,
                                audioHandler: _audioHandler,
                                panelController: slidingUpPanelController,
                                favoriteSlugs: favoriteSlugs,
                                onStationHidden: _onStationHidden,
                                rowTransitions: _rowTransitions,
                                highlight: query,
                                onStationTap: _onSearchResultTap,
                              ),
                              count: searchResults.length,
                              headerHeight: _sectionHeaderHeight,
                            )
                          else if (showsNoFavorites)
                            const SliverToBoxAdapter(child: _NoFavoritesNote())
                          // Also with a chosen category whose stations are
                          // all hidden: its chip is the way back.
                          else if (!onlyFavorites &&
                              (filteredStations.isNotEmpty ||
                                  selectedStationGroup != null))
                            SliverStickyHeader(
                              key: _sortRowAnchor.key,
                              header: Container(
                                height: _sectionHeaderHeight,
                                color: Theme.of(context).scaffoldBackgroundColor,
                                padding: const EdgeInsets.only(left: 16.0, right: 2.0),
                                alignment: Alignment.centerLeft,
                                child: Row(
                                  children: [
                                    Expanded(
                                      child: Align(
                                        alignment: Alignment.centerLeft,
                                        // The label takes touches across the
                                        // row's height, not only on its text.
                                        child: GestureDetector(
                                          behavior: HitTestBehavior.opaque,
                                          onTap: () {
                                            AnalyticsService.instance.capture('button_clicked', {'button_name': 'sort_menu'});
                                            _showSortOptions(context);
                                          },
                                          child: SizedBox(
                                            height: _sectionHeaderHeight,
                                            child: Row(
                                              mainAxisSize: MainAxisSize.min,
                                              children: [
                                                Icon(
                                                  StationSortLabels.icons[_sortOption],
                                                  size: 18,
                                                  color: _sortOption == StationSortOption.recommended
                                                      ? const Color(0xFFF59E0B)
                                                      : Theme.of(context).colorScheme.onSurface,
                                                ),
                                                const SizedBox(width: 8),
                                                Flexible(
                                                  child: Text(
                                                    StationSortLabels.labels[_sortOption] ?? '',
                                                    style: TextStyle(
                                                      fontSize: 17,
                                                      fontWeight: FontWeight.w600,
                                                      color: Theme.of(context).colorScheme.onSurface,
                                                    ),
                                                    maxLines: 1,
                                                    overflow: TextOverflow.ellipsis,
                                                  ),
                                                ),
                                                const SizedBox(width: 4),
                                                Icon(
                                                  Icons.keyboard_arrow_down_rounded,
                                                  size: 20,
                                                  color: Theme.of(context).colorScheme.onSurfaceVariant,
                                                ),
                                                const SizedBox(width: 8),
                                              ],
                                            ),
                                          ),
                                        ),
                                      ),
                                    ),
                                    // The chosen category stands in for the
                                    // filter button, so it stays in view.
                                    if (offersCategories) StationFilterSlot(
                                      child: selectedStationGroup == null
                                          ? KeyedSubtree(
                                              key: const ValueKey('filter'),
                                              child: BarIconButton(
                                                icon: Icons.filter_alt_outlined,
                                                tooltip: 'Filtrează',
                                                height: _sectionHeaderHeight,
                                                onPressed: () {
                                                  AnalyticsService.instance.capture('button_clicked', {'button_name': 'filter_menu'});
                                                  _showFilterOptions(context, stationGroups, null);
                                                },
                                              ),
                                            )
                                          : Padding(
                                              key: ValueKey(selectedStationGroup.id),
                                              padding: const EdgeInsets.only(right: 10),
                                              child: StationGroupChip(
                                                group: selectedStationGroup,
                                                onPressed: () {
                                                  AnalyticsService.instance.capture('button_clicked', {'button_name': 'filter_menu', 'source': 'chip'});
                                                  _showFilterOptions(context, stationGroups, selectedStationGroup);
                                                },
                                                onCleared: () {
                                                  AnalyticsService.instance.capture('button_clicked', {'button_name': 'filter', 'filter_group': 'all', 'source': 'chip'});
                                                  _sortRowAnchor.hold();
                                                  setState(() {
                                                    _stationDataService.selectedStationGroup.add(null);
                                                  });
                                                },
                                              ),
                                            ),
                                    ),
                                  ],
                                ),
                              ),
                              sliver: SliverMainAxisGroup(
                                slivers: [
                                  if (selectedStationGroup != null)
                                    SliverToBoxAdapter(
                                      child: _HiddenInCategoryNote(
                                        text: showsHidden
                                            ? hiddenInCategoryText(
                                                selectedStationGroup.name,
                                                hidden: groupWithHidden
                                                    .where((s) => hiddenSlugs
                                                        .contains(s.slug))
                                                    .length,
                                                total: groupWithHidden.length,
                                              )
                                            : null,
                                      ),
                                    ),
                                  StationsList(
                                    stations: listedStations,
                                    currentStation: currentStation,
                                    audioHandler: _audioHandler,
                                    panelController: slidingUpPanelController,
                                    favoriteSlugs: favoriteSlugs,
                                    onStationHidden: _onStationHidden,
                                    rowTransitions: _rowTransitions,
                                    // Within a category, so a row keeps its
                                    // look-switching layer as it changes.
                                    shownHidden: selectedStationGroup == null
                                        ? null
                                        : showsHidden
                                            ? hiddenSlugs
                                            : const <String>{},
                                    // Hidden, the last on show leaves the
                                    // category empty, so it is listed too.
                                    hidesInPlace: selectedStationGroup != null &&
                                        (showsHidden ||
                                            filteredStations.length == 1),
                                    onShowHidden: _showHiddenInPlace,
                                    onStationTap:
                                        _searching ? _onSearchResultTap : null,
                                    // The dimmed hidden stations of a
                                    // category stay rows, with their button.
                                    tiles: tiles && !showsHidden,
                                  ),
                                ],
                              ),
                            ),
                          // Bottom inset so the last rows clear the collapsed
                          // mini player. Once, at the very end of the scroll
                          // view — not per section. Animates 0 <-> the
                          // collapsed panel's height as the player appears /
                          // disappears: the list, like the panel, runs to the
                          // screen's bottom edge.
                          MiniPlayerBottomInset(
                            visible: currentStation != null,
                            bottomInset: panelBottomInset,
                          ),
                          // Plus room for the docked offline snackbar while
                          // it shows, so the last rows stay reachable.
                          StatusSnackbarListInset(inset: _statusListInset),
                        ],
                        ),
                        ),
                      ),
                      ),
              ),
              ),
              collapsed: currentStation != null && stations.isNotEmpty
                  ? Container(
                      padding: EdgeInsets.only(
                          bottom: 4 + panelBottomInset, left: 8, right: 8),
                      color: Theme.of(context).scaffoldBackgroundColor,
                      child: MiniAudioPlayer(
                        currentStation: currentStation,
                        audioHandler: _audioHandler,
                        panelController: slidingUpPanelController,
                      ),
                    )
                  : null,
              panelBuilder: () => Container(
                decoration: const BoxDecoration(
                  color: Colors.transparent,
                  borderRadius: BorderRadius.only(
                    topLeft: Radius.circular(16.0),
                    topRight: Radius.circular(16.0),
                  ),
                ),
                child: currentStation != null
                    ? FullAudioPlayer(
                        audioHandler: _audioHandler,
                        slidingUpPanelController: slidingUpPanelController,
                        panelTravel: panelMaxHeight - panelMinHeight,
                        bottomInset: panelBottomInset,
                      )
                    : null,
              ),
            ),
              // Offline, back online and station errors, one at a time,
              // above the mini player and rising with the full player.
              Positioned.fill(
                child: StatusSnackbarOverlay(
                  controller: _statusSnackbar,
                  panelPosition: _panelSlide,
                  panelTravel: panelMaxHeight - panelMinHeight,
                  dockedBottom: statusSnackbarDockedBottom(
                    hasMiniPlayer: hasMiniPlayer,
                    bottomSafeArea: bottomPadding,
                    panelBottomInset: panelBottomInset,
                  ),
                  listInset: _statusListInset,
                  listReservedInset:
                      currentStation != null ? panelMinHeight : 0,
                  hasMiniPlayer: hasMiniPlayer,
                  onRetry: _retryCurrentStation,
                  onUndo: _undoHide,
                ),
              ),
            ],
            );
          }),
    );
  }

  /// Plays the station [stationSlug] names; a playlist starts at the item
  /// [playlistItemId], when the link named one it still has.
  Future<void> playByStationSlug(
    String stationSlug, {
    int? playlistItemId,
  }) async {
    developer.log("playByStationSlug:$stationSlug item:$playlistItemId");
    await waitForStationsUpdate();
    // Look up directly from the source-of-truth (StationDataService) to avoid
    // race condition where stationsMediaItems hasn't been updated yet.
    final allStations = _stationDataService.stations.value;
    final station = allStations.cast<Station?>().firstWhere(
      (s) => s!.slug == stationSlug,
      orElse: () => null,
    );
    if (station != null) {
      developer.log("found station:${station.title}");
      // The link decided what plays on this launch; a later fallback must
      // not replace it with the last-played station.
      autoPlayProcessed = true;
      await _audioHandler.playStation(
        station,
        fromFavorites: false,
        startPlaylistItemId: playlistItemId,
      );
    } else {
      developer.log("station not found:$stationSlug");
      // An unknown or stale link should still open the app the way a plain
      // launch does. No-op if autoplay already ran for this launch.
      playerAutoplay();
    }
  }

  Future<void> waitForStationsUpdate() {
    if (_stationDataService.stations.value.isNotEmpty) return Future.value();
    return _stationDataService.stations.stream
        .firstWhere((stations) => stations.isNotEmpty)
        .timeout(const Duration(seconds: 5), onTimeout: () => <Station>[]);
  }

  Future<void> processIntentUri(Uri? uri) async {
    try {
      developer.log("processIntentUri:$uri");
      if (uri == null) {
        playerAutoplay();
        return;
      }
      if (_isDuplicateLink(uri)) return;
      _openedByLink = true;
      // An admin's preview link: unpublished announcements on this phone.
      if (uri.scheme == 'radiocrestin' && uri.host == 'anunturi-preview') {
        unawaited(_announcements
            .setPreviewToken(uri.queryParameters['token']));
        playerAutoplay();
        return;
      }

      // A story's page on the website, or its "open in app".
      final storySlug = storySlugFromUri(uri);
      if (storySlug != null) {
        unawaited(_openStoryFromLink(storySlug));
        return;
      }

      final stationSlug = Utils.stationSlugFromUri(uri);
      if (stationSlug.isEmpty) {
        // A root link (e.g. sharing the app itself) names no station.
        playerAutoplay();
        return;
      }
      playByStationSlug(
        stationSlug,
        playlistItemId: Utils.playlistItemIdFromUri(uri),
      );
    } catch (e) {
      developer.log("processIntentUri error:$e");
    }
  }

  /// Whether [uri] is the same link handled moments ago (the cold-start
  /// double delivery). A later re-tap of the same link or NFC tag falls
  /// outside the window and is handled again.
  bool _isDuplicateLink(Uri uri) {
    final link = uri.toString();
    final now = DateTime.now();
    final lastAt = _lastLinkAt;
    if (link == _lastLink &&
        lastAt != null &&
        now.difference(lastAt) < _duplicateLinkWindow) {
      return true;
    }
    _lastLink = link;
    _lastLinkAt = now;
    return false;
  }

  /// Whether no activity shows the app: Android started it for its player
  /// alone, when Bluetooth, Android Auto or the system's media controls
  /// bound the player's service (also right after an install or update).
  /// The lifecycle is then unknown or detached until an activity attaches.
  static bool get _launchedWithoutScreen {
    if (!Platform.isAndroid) return false;
    final state = WidgetsBinding.instance.lifecycleState;
    return state == null || state == AppLifecycleState.detached;
  }

  /// The launch's autoplay, once the app shows: the listener opened it.
  void _autoplayOnceShown() {
    if (!_autoplayWhenShown) return;
    _autoplayWhenShown = false;
    // A station chosen meanwhile (the car's own autoplay, a pick in
    // Android Auto, a widget, Cast) already decided what plays, and a
    // pause made since stays.
    if (_audioHandler.currentStation.valueOrNull != null) {
      autoPlayProcessed = true;
      return;
    }
    playerAutoplay();
  }

  Future<void> playerAutoplay() async {
    // Without a screen the listener didn't open the app: starting the last
    // station then played it on its own, seconds after an install with
    // Bluetooth on. It starts when they open the app. A connected car
    // starts its own (CarPlayService), whether the app shows or not.
    if (!autoPlayProcessed && _launchedWithoutScreen) {
      _autoplayWhenShown = true;
      return;
    }
    if(!autoPlayProcessed) {
      autoPlayProcessed = true;
      await waitForStationsUpdate();
      // A Home Screen widget's button launched the app: it already chose
      // what plays.
      if (getIt.isRegistered<HomeWidgetService>() &&
          getIt<HomeWidgetService>().playbackCommanded) {
        return;
      }
      final prefs = getIt<SharedPreferences>();
      final autoStart = prefs.getBool('_autoStartStation') ?? false;
      var station = await _audioHandler.getLastPlayedStation();
      if (station == null) return;

      // Suppress autoplay when the cold start came from the recents list
      // (Android task switcher) — the user is just inspecting the app, not
      // re-launching it. CarPlay/Android Auto override this: a connected car
      // means the user wants playback regardless of how the phone UI started.
      // iOS always reports "launcher" because the platform can't distinguish
      // icon-tap from switcher-tap, so iOS users always get the silent
      // autoplay path.
      final source = await LaunchSourceService.get();
      final carConnected = _audioHandler.isCarConnected;
      final fromRecents =
          source == LaunchSource.recents && !carConnected;

      if (autoStart && !fromRecents) {
        _audioHandler.playStation(station);
      } else {
        _audioHandler.selectStation(station);
      }
    }
  }

  /// iOS-only: re-engage playback when the app comes back to the foreground
  /// after the user paused. Mirrors the cold-start autoplay rule — if the
  /// user has the "Pornește automat ultima stație" setting on, every
  /// foreground is treated like an icon tap. CarPlay handles its own
  /// autoplay-on-connect, and casting owns playback while active, so both
  /// are skipped here. `playStation` short-circuits when the station is
  /// already playing/loading, so a quick app-switch round-trip is a no-op.
  Future<void> _resumeAutoplayIfNeeded() async {
    // The listener left for a video: the radio stays paused.
    if (AutoplayHold.consume()) return;
    if (_audioHandler.playbackState.value.playing) return;
    if (_audioHandler.isCasting) return;
    if (_audioHandler.isCarConnected) return;

    final prefs = getIt<SharedPreferences>();
    final autoStart = prefs.getBool('_autoStartStation') ?? false;
    if (!autoStart) return;

    final station = _audioHandler.currentStation.valueOrNull
        ?? await _audioHandler.getLastPlayedStation();
    if (station == null) return;

    _audioHandler.playStation(station);
  }
}

/// What the list says above a category's hidden stations shown in their
/// places: "Toate cele 4 stații din Worship sunt ascunse.", or how many
/// still are once some were added back. Null when none is.
@visibleForTesting
String? hiddenInCategoryText(
  String category, {
  required int hidden,
  required int total,
}) {
  String stations(int count) =>
      romanianCount(count, one: 'post', many: 'posturi');
  if (hidden == 0) return null;
  if (hidden == total) {
    return total == 1
        ? 'Singurul post din „$category” e ascuns.'
        : 'Toate cele ${stations(total)} din „$category” sunt ascunse.';
  }
  return hidden == 1
      ? 'Un post din „$category” e ascuns.'
      : '${stations(hidden)} din „$category” sunt ascunse.';
}

/// Clips the page under the player panel to what shows above the panel,
/// its rounded top corners included.
///
/// The open player covers nine tenths of the screen, yet the station list
/// under it was drawn again on every frame the player animated; on a
/// low-end phone's GPU that cost frames going to the next station.
class _AbovePanelClipper extends CustomClipper<Rect> {
  _AbovePanelClipper({
    required this.slide,
    required this.minHeight,
    required this.maxHeight,
  }) : super(reclip: slide);

  /// The panel's position, 0 closed to 1 open.
  final ValueNotifier<double> slide;
  final double minHeight;
  final double maxHeight;

  /// The panel's corner radius: the page shows in its rounded corners.
  static const double _cornerRadius = 16;

  @override
  Rect getClip(Size size) {
    final panelHeight = minHeight + slide.value * (maxHeight - minHeight);
    final shown = size.height - panelHeight + _cornerRadius;
    return Rect.fromLTWH(0, 0, size.width, shown.clamp(0.0, size.height));
  }

  @override
  bool shouldReclip(_AbovePanelClipper oldClipper) =>
      oldClipper.slide != slide ||
      oldClipper.minHeight != minHeight ||
      oldClipper.maxHeight != maxHeight;
}

/// The line above a category's hidden stations shown in their places,
/// with a crossed eye; it opens and closes as it comes and goes, and its
/// text fades as the count changes.
/// What the home page says when Settings' "Categorii" shows only
/// "Favorite" and there is none yet: how to add one.
class _NoFavoritesNote extends StatelessWidget {
  const _NoFavoritesNote();

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.fromLTRB(32, 56, 32, 24),
      child: Column(
        children: [
          Icon(Icons.favorite_border_rounded,
              size: 40, color: scheme.onSurfaceVariant),
          const SizedBox(height: 16),
          Text(
            'Niciun post la Favorite',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w600,
              color: scheme.onSurface,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            'Caută un post cu lupa de sus și apasă inima de lângă el sau '
            'alege „Toate” în Setări → Categorii ca să vezi toate posturile.',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 14,
              height: 1.45,
              color: scheme.onSurfaceVariant,
            ),
          ),
        ],
      ),
    );
  }
}

class _HiddenInCategoryNote extends StatelessWidget {
  const _HiddenInCategoryNote({required this.text});

  final String? text;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context)
        .colorScheme
        .onSurfaceVariant
        .withValues(alpha: 0.8);
    final text = this.text;
    return AnimatedSize(
      duration: const Duration(milliseconds: 250),
      curve: Curves.easeInOut,
      alignment: Alignment.topCenter,
      child: text == null
          ? const SizedBox(width: double.infinity)
          : Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Row(
                children: [
                  Icon(Icons.visibility_off_outlined, size: 16, color: color),
                  const SizedBox(width: 8),
                  Expanded(
                    child: AnimatedSwitcher(
                      duration: const Duration(milliseconds: 250),
                      layoutBuilder: (current, previous) => Stack(
                        alignment: Alignment.centerLeft,
                        children: [...previous, if (current != null) current],
                      ),
                      child: Text(
                        text,
                        key: ValueKey(text),
                        style: TextStyle(
                          fontSize: 14,
                          height: 1.4,
                          color: color,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
    );
  }
}

/// The app bar while searching: the field, which takes the keyboard as it
/// comes, and "Anulează", which gives the app bar back.
class _HomeSearchBar extends StatefulWidget {
  const _HomeSearchBar({
    super.key,
    required this.onChanged,
    required this.onCancel,
    this.initialText,
  });

  /// What the field starts with (a song a story asked for).
  final String? initialText;

  /// Called with the text as the listener types it.
  final ValueChanged<String> onChanged;

  final VoidCallback onCancel;

  @override
  State<_HomeSearchBar> createState() => _HomeSearchBarState();
}

class _HomeSearchBarState extends State<_HomeSearchBar> {
  late final TextEditingController _text =
      TextEditingController(text: widget.initialText);
  final FocusNode _focus = FocusNode();

  /// The field's height, within the app bar's.
  static const double _height = 44;

  @override
  void dispose() {
    _text.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _clear() {
    _text.clear();
    widget.onChanged('');
    _focus.requestFocus();
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final faint = scheme.onSurface.withValues(alpha: 0.55);
    final shape = BorderRadius.circular(_height / 2);
    const iconBox = BoxConstraints(minWidth: _height, minHeight: _height);
    return Row(
      children: [
        Expanded(
          child: SizedBox(
            height: _height,
            child: TextField(
              controller: _text,
              focusNode: _focus,
              autofocus: true,
              onChanged: widget.onChanged,
              // A touch anywhere else closes the keyboard, as on iOS and
              // Android search screens; Flutter keeps it open on phones.
              // The clear button is part of the field, so it doesn't.
              onTapOutside: (_) => _focus.unfocus(),
              textInputAction: TextInputAction.search,
              // Names of stations, songs and singers, not words to correct.
              autocorrect: false,
              enableSuggestions: false,
              cursorColor: scheme.primary,
              textAlignVertical: TextAlignVertical.center,
              style: TextStyle(fontSize: 16, color: scheme.onSurface),
              decoration: InputDecoration(
                hintText: 'Caută posturi sau melodii',
                hintStyle: TextStyle(fontSize: 16, color: faint),
                prefixIcon: Icon(Icons.search_rounded, size: 22, color: faint),
                prefixIconConstraints: iconBox,
                suffixIcon: ValueListenableBuilder<TextEditingValue>(
                  valueListenable: _text,
                  builder: (context, value, _) => value.text.isEmpty
                      ? const SizedBox.shrink()
                      : IconButton(
                          onPressed: _clear,
                          tooltip: 'Șterge textul',
                          constraints: const BoxConstraints.tightFor(
                            width: _height,
                            height: _height,
                          ),
                          padding: EdgeInsets.zero,
                          icon: Icon(Icons.cancel, size: 20, color: faint),
                        ),
                ),
                suffixIconConstraints: iconBox,
                isDense: true,
                contentPadding: EdgeInsets.zero,
                filled: true,
                fillColor: scheme.onSurface.withValues(alpha: 0.06),
                border: OutlineInputBorder(
                  borderRadius: shape,
                  borderSide: BorderSide.none,
                ),
                enabledBorder: OutlineInputBorder(
                  borderRadius: shape,
                  borderSide: BorderSide.none,
                ),
                focusedBorder: OutlineInputBorder(
                  borderRadius: shape,
                  borderSide: BorderSide(color: scheme.primary, width: 2),
                ),
              ),
            ),
          ),
        ),
        TextButton(
          onPressed: widget.onCancel,
          style: TextButton.styleFrom(
            foregroundColor: scheme.primary,
            minimumSize: const Size(0, _height),
            tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            padding: const EdgeInsets.symmetric(horizontal: 12),
            textStyle:
                const TextStyle(fontSize: 16, fontWeight: FontWeight.w500),
          ),
          child: const Text('Anulează'),
        ),
      ],
    );
  }
}

/// The stations whose names match the search, under a header that counts
/// them; a line saying there are none when none does.
class _SearchResults extends StatelessWidget {
  const _SearchResults({
    required this.query,
    required this.list,
    required this.count,
    required this.headerHeight,
  });

  final String query;

  /// The rows of the matching stations.
  final Widget list;

  final int count;
  final double headerHeight;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final faint = theme.colorScheme.onSurface.withValues(alpha: 0.6);
    if (count == 0) {
      return SliverToBoxAdapter(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 28),
          child: Text(
            'Nu am găsit niciun post pentru „$query”.',
            textAlign: TextAlign.center,
            style: TextStyle(fontSize: 15, height: 1.5, color: faint),
          ),
        ),
      );
    }
    return SliverStickyHeader(
      header: Container(
        height: headerHeight,
        color: theme.scaffoldBackgroundColor,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(
          children: [
            Expanded(
              child: Text(
                'Toate posturile',
                style: TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w600,
                  color: theme.colorScheme.onSurface,
                ),
              ),
            ),
            Text(
              romanianCount(count, one: 'post', many: 'posturi'),
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w500,
                color: faint,
              ),
            ),
          ],
        ),
      ),
      sliver: list,
    );
  }
}

/// The announcement card, which grows in when announcements arrive and
/// shrinks away when the last one is closed.
class _AnnouncementSlot extends StatelessWidget {
  const _AnnouncementSlot({required this.promo, required this.service});

  final HomePromo? promo;
  final AnnouncementsService service;

  @override
  Widget build(BuildContext context) {
    final promo = this.promo;
    return AnimatedSize(
      duration: const Duration(milliseconds: 300),
      curve: Curves.easeInOut,
      alignment: Alignment.topCenter,
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 250),
        child: promo is AnnouncementPromo
            ? AnnouncementCard(
                key: const ValueKey('announcements'),
                items: promo.announcements.items,
                service: service,
                autoplaySeconds: promo.announcements.settings.autoplaySeconds,
                leadStation: promo.announcements.leadStation,
                // As wide as the station cards under it.
                margin: const EdgeInsets.fromLTRB(
                  StationsList.cardSideInset,
                  12,
                  StationsList.cardSideInset,
                  4,
                ),
              )
            : const SizedBox(
                key: ValueKey('no-announcements'),
                width: double.infinity,
              ),
      ),
    );
  }
}
