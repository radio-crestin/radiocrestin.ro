import 'dart:async';
import 'dart:developer' as developer;
import 'dart:io' show Platform;

import 'package:flutter/foundation.dart' show protected;
import 'package:flutter/widgets.dart' show AppLifecycleListener;
import 'package:flutter_chrome_cast/flutter_chrome_cast.dart';
import 'package:rxdart/rxdart.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../globals.dart' as globals;
import '../types/Station.dart';
import '../utils.dart';
import 'analytics_service.dart';

class CastService {
  static const _tag = 'CastService';

  /// Google's Default Media Receiver. It needs no registration and draws
  /// the LOAD's music metadata on the TV: the station small on top, the
  /// song large, its artist under it, and the artwork beside them.
  static const _defaultReceiverAppId = 'CC1AD845';

  /// Radio Creștin's own receiver (`cast_receiver/`, served at
  /// cast.radiocrestin.ro), the Apple TV's resting screen: empty until it
  /// is registered in the Cast SDK Developer Console. How to register it
  /// and switch to it: `docs/cast_testing.md`.
  static const _radioCrestinReceiverAppId = '';

  /// The receiver the TV launches.
  static const receiverAppId = _radioCrestinReceiverAppId == ''
      ? _defaultReceiverAppId
      : _radioCrestinReceiverAppId;

  /// Our receiver follows the songs itself, from the API: the phone sends
  /// it no new LOAD when the song changes, which would restart the stream.
  static const _receiverFollowsSongs = receiverAppId != _defaultReceiverAppId;

  /// How long a receiver gets to report that a LOAD started; past it the
  /// LOAD is sent once more (see [_loadOnReceiver]).
  static const _loadConfirmTimeout = Duration(seconds: 6);

  /// Set once the user has tapped the cast button, i.e. has seen the
  /// Local Network prompt. From then on discovery starts at launch, so
  /// the device list is ready and the SDK can resume a saved session.
  static const _discoveryUnlockedKey = 'cast_discovery_unlocked';

  /// [deferDiscoveryUntilFirstTap] defaults to iOS, where the first Cast
  /// scan shows the Local Network permission prompt. Deferring it to the
  /// cast button tap gives the prompt context instead of firing it on
  /// install or update.
  CastService({
    required SharedPreferences prefs,
    bool? deferDiscoveryUntilFirstTap,
  })  : _prefs = prefs,
        _deferDiscoveryUntilFirstTap =
            deferDiscoveryUntilFirstTap ?? Platform.isIOS;

  final SharedPreferences _prefs;
  final bool _deferDiscoveryUntilFirstTap;

  bool get _discoveryUnlocked =>
      !_deferDiscoveryUntilFirstTap ||
      (_prefs.getBool(_discoveryUnlockedKey) ?? false);

  final BehaviorSubject<List<GoogleCastDevice>> devices =
      BehaviorSubject.seeded([]);
  final BehaviorSubject<bool> isCasting = BehaviorSubject.seeded(false);
  final BehaviorSubject<GoogleCastConnectState> connectionState =
      BehaviorSubject.seeded(GoogleCastConnectState.disconnected);

  /// Cast player state streamed from the receiver via mediaStatusStream.
  final BehaviorSubject<CastMediaPlayerState> castPlayerState =
      BehaviorSubject.seeded(CastMediaPlayerState.unknown);

  /// Friendly name of the currently connected Cast device (e.g. "Living Room TV").
  final BehaviorSubject<String?> connectedDeviceName =
      BehaviorSubject.seeded(null);

  StreamSubscription? _devicesSubscription;
  StreamSubscription? _sessionSubscription;
  StreamSubscription? _mediaStatusSubscription;

  /// Android only: drops Cast discovery while the app is not visible.
  AppLifecycleListener? _lifecycleListener;

  bool _discoveryStarted = false;

  /// Last station slug sent to Cast — prevents duplicate loadMedia calls
  /// when the station changes. Does NOT block metadata-only updates.
  String? lastCastSlug;

  /// The stream URL currently loaded on the Cast device. Used to re-load
  /// the same stream with updated metadata without picking a new URL.
  String? _lastCastStreamUrl;

  /// What the TV shows now ([_metadataKey]): a song change that shows the
  /// same sends nothing.
  String? _lastMetadataKey;

  /// Counts the LOADs sent, so a LOAD's retry knows a newer one came.
  int _loadGeneration = 0;

  /// True when the current Cast session was started by another sender
  /// (another phone, another app) and this app is merely observing /
  /// controlling playback. While set, metadata refreshes are suppressed
  /// — replacing the media would clobber the other sender's session.
  /// Cleared automatically when we call `castStation()` (the user picked
  /// a station from this app, so we take ownership).
  bool _adoptedSession = false;

  /// Mark the currently connected Cast session as adopted — tells
  /// `updateCastMetadata` to no-op so we don't send a LOAD that would
  /// replace another sender's media.
  void markSessionAdopted() {
    _adoptedSession = true;
    _log('Session marked as adopted (external sender) — '
        'metadata pushes suppressed');
  }

  void _log(String message) {
    developer.log('$_tag: $message');
    // Also print to system console for easier debugging
    print('[$_tag] $message');
  }

  /// The Cast receiver's current MediaStatus, or `null` if no media is
  /// loaded / the session hasn't reported yet. Backed by a BehaviorSubject
  /// inside the plugin so it's synchronous after the first event arrives.
  GoggleCastMediaStatus? get currentMediaStatus =>
      GoogleCastRemoteMediaClient.instance.mediaStatus;

  /// Waits up to [timeout] for the Cast receiver to report a MediaStatus
  /// with non-empty `mediaInformation.contentId`. Used when adopting an
  /// in-progress Cast session so we don't clobber another sender's media
  /// with our own LOAD before we've seen what's already playing.
  Future<GoggleCastMediaStatus?> waitForActiveMediaStatus({
    Duration timeout = const Duration(milliseconds: 800),
  }) async {
    final existing = currentMediaStatus;
    if (_hasActiveMedia(existing)) return existing;
    try {
      return await GoogleCastRemoteMediaClient.instance.mediaStatusStream
          .firstWhere(_hasActiveMedia)
          .timeout(timeout);
    } catch (_) {
      return currentMediaStatus;
    }
  }

  bool _hasActiveMedia(GoggleCastMediaStatus? status) {
    final id = status?.mediaInformation?.contentId;
    return id != null && id.isNotEmpty;
  }

  /// Identifies which [Station] the Cast receiver is currently playing by
  /// matching its MediaInformation against each station's declared stream
  /// URLs. Query parameters (tracking refs etc.) are stripped before
  /// comparison — our app appends `?ref=...&s=...` and other senders may
  /// append different params, so only the bare URL is load-bearing.
  /// Returns `null` when nothing matches (another app is casting) or
  /// MediaStatus has no content yet.
  Station? matchStationFromCastMedia(
    List<Station> stations,
    GoggleCastMediaStatus? status,
  ) {
    final info = status?.mediaInformation;
    if (info == null) return null;
    final candidates = <String>[
      info.contentId,
      info.contentUrl?.toString() ?? '',
    ].where((s) => s.isNotEmpty).map(_stripQuery).toSet();
    if (candidates.isEmpty) return null;

    for (final station in stations) {
      final streams = Utils.getStationStreamObjects(station.rawStationData);
      for (final entry in streams) {
        final url = entry['url'] ?? '';
        if (url.isEmpty) continue;
        if (candidates.contains(_stripQuery(url))) return station;
      }
    }
    return null;
  }

  String _stripQuery(String url) {
    final idx = url.indexOf('?');
    return idx >= 0 ? url.substring(0, idx) : url;
  }

  Future<void> initialize() async {
    _log('Initializing with appId=$receiverAppId, platform=${Platform.operatingSystem}');
    try {
      // Configure Cast context with app ID — MUST happen before discovery
      if (Platform.isIOS) {
        _log('Setting up iOS Cast options...');
        await GoogleCastContext.instance.setSharedInstanceWithOptions(
          IOSGoogleCastOptions(
            GoogleCastDiscoveryCriteriaInitialize.initWithApplicationID(
              receiverAppId,
            ),
            suspendSessionsWhenBackgrounded: false,
            // Discovery is started from Dart, see `_discoveryUnlocked`.
            disableDiscoveryAutostart: true,
            startDiscoveryAfterFirstTapOnCastButton: false,
            stopReceiverApplicationWhenEndingSession: true,
            stopCastingOnAppTerminated: true,
          ),
        );
        _log('iOS Cast options set successfully');
      } else {
        _log('Setting up Android Cast options...');
        await GoogleCastContext.instance.setSharedInstanceWithOptions(
          GoogleCastOptionsAndroid(
            appId: receiverAppId,
            stopCastingOnAppTerminated: true,
          ),
        );
        _log('Android Cast options set successfully');
      }

      _devicesSubscription = GoogleCastDiscoveryManager.instance.devicesStream
          .listen((deviceList) {
        devices.add(deviceList);
        _log('Devices updated: ${deviceList.length} device(s)${deviceList.isNotEmpty ? ': ${deviceList.map((d) => '${d.friendlyName} (${d.modelName})').join(', ')}' : ''}');
      }, onError: (e) {
        _log('Devices stream error: $e');
      });

      _sessionSubscription = GoogleCastSessionManager
          .instance.currentSessionStream
          .listen((session) {
        // Read state from the session object directly (more reliable than the getter)
        final state = session?.connectionState ?? GoogleCastConnectState.disconnected;
        connectionState.add(state);
        final wasCasting = isCasting.value;
        final nowCasting = state == GoogleCastConnectState.connected;
        isCasting.add(nowCasting);
        connectedDeviceName.add(nowCasting ? session?.device?.friendlyName : null);
        if (!nowCasting) {
          castPlayerState.add(CastMediaPlayerState.unknown);
          _lastCastStreamUrl = null;
          _adoptedSession = false;
        }
        _log('Session changed: state=$state, wasCasting=$wasCasting, nowCasting=$nowCasting, device=${session?.device?.friendlyName}');
        if (nowCasting != wasCasting) {
          // The model only: a device's own name is the listener's.
          AnalyticsService.instance.log(
            nowCasting ? 'cast connected' : 'cast disconnected',
            {'device_model': session?.device?.modelName},
          );
        }
      }, onError: (e) {
        _log('Session stream error: $e');
      });

      // Subscribe to remote media status for real-time playback state sync
      _mediaStatusSubscription = GoogleCastRemoteMediaClient
          .instance.mediaStatusStream
          .listen((status) {
        if (status != null) {
          final prev = castPlayerState.value;
          castPlayerState.add(status.playerState);
          if (prev != status.playerState) {
            _log('Cast player state: $prev -> ${status.playerState}');
            AnalyticsService.instance.logDebug(
                'cast player state', {'state': status.playerState.name});
          }
        }
      }, onError: (e) {
        _log('Media status stream error: $e');
      });

      if (_discoveryUnlocked) {
        startDiscovery();
      } else {
        _log('Discovery deferred until the first cast button tap');
      }

      if (Platform.isAndroid) {
        // An active MediaRouter discovery request keeps mDNS and Wi-Fi
        // multicast running through hours of screen-off playback; Google
        // asks apps to remove it in onStop. Only the cast button reads the
        // device list, which stays cached and is rescanned on tap. iOS
        // already drops to a passive scan in the background.
        _lifecycleListener ??= AppLifecycleListener(
          onHide: () {
            if (connectionState.value ==
                GoogleCastConnectState.disconnected) {
              stopDiscovery();
            }
          },
          onShow: startDiscovery,
        );
      }
    } catch (e, st) {
      _log('Initialize failed: $e\n$st');
      AnalyticsService.instance.logWarning('cast init failed', {'error': '$e'});
    }
  }

  /// Called when the user taps the cast button. The first tap starts
  /// discovery, which shows the iOS Local Network prompt; later taps
  /// re-issue the Bonjour browse so a user who denied the prompt can
  /// recover after enabling Settings → Radio Creștin → Local Network.
  void onCastButtonTapped() {
    if (!_discoveryUnlocked) {
      _prefs.setBool(_discoveryUnlockedKey, true);
    }
    restartDiscovery();
  }

  void startDiscovery() {
    if (_discoveryStarted) return;
    _discoveryStarted = true;
    try {
      GoogleCastDiscoveryManager.instance.startDiscovery();
      _log('Discovery started');
    } catch (e) {
      _discoveryStarted = false;
      _log('startDiscovery failed: $e');
    }
  }

  /// Restart discovery — useful when the user opens the device picker
  /// to force a fresh scan of the network.
  void restartDiscovery() {
    _log('Restarting discovery');
    if (_discoveryStarted) {
      try {
        GoogleCastDiscoveryManager.instance.stopDiscovery();
      } catch (_) {}
    }
    _discoveryStarted = false;
    startDiscovery();
  }

  void stopDiscovery() {
    if (!_discoveryStarted) return;
    _discoveryStarted = false;
    try {
      GoogleCastDiscoveryManager.instance.stopDiscovery();
      _log('Discovery stopped');
    } catch (e) {
      _log('stopDiscovery failed: $e');
    }
  }

  Future<bool> connectToDevice(GoogleCastDevice device) async {
    _log('Connecting to ${device.friendlyName} (model: ${device.modelName})');
    try {
      await GoogleCastSessionManager.instance
          .startSessionWithDevice(device);
      _log('Connect request sent to ${device.friendlyName}');
      AnalyticsService.instance.capture('cast_connected', {
        'device_name': device.friendlyName,
      });
      return true;
    } catch (e, st) {
      _log('Connect failed: $e\n$st');
      AnalyticsService.instance.logWarning('cast connect failed', {
        'device_model': device.modelName,
        'error': '$e',
      });
      return false;
    }
  }

  Future<void> disconnect() async {
    _log('Disconnecting');
    try {
      // Stop playback on Cast device first, then end session
      try { await GoogleCastRemoteMediaClient.instance.stop(); } catch (_) {}
      await GoogleCastSessionManager.instance.endSessionAndStopCasting();
      lastCastSlug = null;
      _lastCastStreamUrl = null;
      _adoptedSession = false;
      _log('Disconnected successfully');
      AnalyticsService.instance.capture('cast_disconnected');
    } catch (e) {
      _log('Disconnect failed: $e');
    }
  }

  Future<void> play() async {
    if (!isCasting.value) return;
    _log('play on Cast');
    try {
      await GoogleCastRemoteMediaClient.instance.play();
    } catch (e) {
      _log('play failed: $e');
    }
  }

  Future<void> pause() async {
    if (!isCasting.value) return;
    _log('pause on Cast');
    try {
      await GoogleCastRemoteMediaClient.instance.pause();
    } catch (e) {
      _log('pause failed: $e');
    }
  }

  Future<void> stop() async {
    if (!isCasting.value) return;
    _log('stop on Cast');
    try {
      await GoogleCastRemoteMediaClient.instance.stop();
    } catch (e) {
      _log('stop failed: $e');
    }
  }

  Future<void> castStation(Station station) async {
    _log('castStation called: station=${station.title}, isCasting=${isCasting.value}');
    if (!isCasting.value) {
      _log('castStation: not casting, skipping');
      return;
    }

    final pick = _pickCastStream(station);
    if (pick == null) {
      _log('castStation: no stream URL for station ${station.title}');
      AnalyticsService.instance
          .logWarning('cast no stream', {'station_slug': station.slug});
      return;
    }

    // The user picked a station from this app — we own the session now.
    // Any prior "adopted" state ends here; metadata pushes resume.
    _adoptedSession = false;

    final trackedUrl = _addCastTrackingParams(pick.url);
    _lastCastStreamUrl = trackedUrl;
    _lastMetadataKey = _metadataKey(station);

    _log('castStation: loadMedia $trackedUrl (type=${pick.type})');
    final started = await _loadUntilStarted(
        _buildMediaInfo(station, trackedUrl), ++_loadGeneration);
    if (!started) {
      AnalyticsService.instance.logWarning('cast load failed', {
        'station_slug': station.slug,
        'stream_type': pick.type,
      });
      return;
    }
    AnalyticsService.instance.capture('cast_station', {
      'station_id': station.id,
      'station_slug': station.slug,
      'stream_type': pick.type,
    });
    AnalyticsService.instance.log('cast station', {
      'station_slug': station.slug,
      'stream_type': pick.type,
    });
  }

  /// Sends [media] and waits for the receiver to start it, sending it once
  /// more if it doesn't: the Cast SDK drops, without an error, a LOAD sent
  /// before the new session's media channel is open. Gives up when a newer
  /// LOAD ([load] is no longer [_loadGeneration]) or a disconnect came.
  Future<bool> _loadUntilStarted(
      GoogleCastMediaInformation media, int load) async {
    for (var attempt = 1; attempt <= 2; attempt++) {
      try {
        await loadOnReceiver(media);
      } catch (e) {
        _log('LOAD failed: $e');
      }
      if (await _receiverStarted()) return true;
      if (load != _loadGeneration || !isCasting.value) return false;
      _log('LOAD not started after ${_loadConfirmTimeout.inSeconds}s '
          '(attempt $attempt)');
    }
    return false;
  }

  /// Whether the receiver reports media loading or playing within
  /// [_loadConfirmTimeout].
  Future<bool> _receiverStarted() async {
    const starting = {
      CastMediaPlayerState.loading,
      CastMediaPlayerState.buffering,
      CastMediaPlayerState.playing,
    };
    try {
      await castPlayerState.stream
          .firstWhere(starting.contains)
          .timeout(_loadConfirmTimeout);
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Sends a LOAD of [media] to the receiver: the one place a LOAD leaves
  /// the app, which the e2e tests' fake receiver overrides.
  ///
  /// `customData` goes in the media (read on iOS) and in the request (on
  /// Android).
  @protected
  Future<void> loadOnReceiver(GoogleCastMediaInformation media) =>
      GoogleCastRemoteMediaClient.instance
          .loadMedia(media, customData: media.customData);

  /// Shows the new song on the TV, on the stream already playing. Called
  /// when the station poll sees a new song while casting.
  ///
  /// The Default Media Receiver only takes new metadata with a new LOAD,
  /// which restarts the stream for a moment, so one is sent only when what
  /// the TV shows changes. Our own receiver follows the songs itself.
  Future<void> updateCastMetadata(Station station) async {
    if (!isCasting.value || _receiverFollowsSongs) return;
    if (_adoptedSession) {
      // Another sender owns this session — they're already pushing
      // metadata. Sending our own LOAD would replace their media.
      return;
    }
    final castUrl = _lastCastStreamUrl;
    if (castUrl == null) {
      _log('updateCastMetadata: no active stream, falling back to full castStation');
      return castStation(station);
    }
    final key = _metadataKey(station);
    if (key == _lastMetadataKey) return;
    _lastMetadataKey = key;
    _loadGeneration++;
    _log('updateCastMetadata: reloading with updated metadata for ${station.title}');
    try {
      await loadOnReceiver(_buildMediaInfo(station, castUrl));
    } catch (e) {
      _log('updateCastMetadata: FAILED: $e');
    }
  }

  /// What the TV shows for [station]: its song, artist and artwork.
  String _metadataKey(Station station) => [
        station.slug,
        station.songTitle,
        station.songArtist,
        station.rawStationData.now_playing?.song?.thumbnail_url,
      ].join('|');

  /// The LOAD for [station]'s [streamUrl], with the music metadata the
  /// Default Media Receiver draws: the station small on top (`albumName`),
  /// the song large (`title`), its artist, and the song's artwork, else
  /// the station's (`images[0]`). Without a song, the station is the title.
  ///
  /// The song is the one the receiver plays: it plays live, and so the
  /// station data has no listening delay while casting. `customData` is
  /// for our own receiver, which polls the API for the songs.
  GoogleCastMediaInformation _buildMediaInfo(
      Station station, String streamUrl) {
    final stationArt =
        _castImageUrl(station.rawStationData.thumbnail_url ?? '');
    final songArt = _castImageUrl(
        station.rawStationData.now_playing?.song?.thumbnail_url ?? '');
    final images = [
      for (final url in {songArt, stationArt})
        if (url.isNotEmpty) GoogleCastImage(url: Uri.parse(url)),
    ];
    final song = station.songTitle;
    final artist = station.songArtist;
    final contentType = _guessContentType(streamUrl);

    _log('_buildMediaInfo: station=${station.title}, song=$song, '
        'artist=$artist, contentType=$contentType, art=${images.length}');

    return GoogleCastMediaInformation(
      contentId: streamUrl,
      streamType: CastMediaStreamType.live,
      contentUrl: Uri.parse(streamUrl),
      contentType: contentType,
      metadata: GoogleCastMusicMediaMetadata(
        albumName: song.isEmpty ? 'Radio Creștin' : station.title,
        title: song.isEmpty ? station.title : song,
        artist: song.isEmpty || artist.isEmpty ? null : artist,
        images: images,
      ),
      customData: {
        'stationSlug': station.slug,
        'stationTitle': station.title,
        'stationArtwork': stationArt,
      },
    );
  }

  /// Pick a stream for Cast. Skips HLS entirely (audio-only Google/Nest
  /// receivers hang on HLS LOAD) and returns the first non-HLS stream in
  /// API order. Returns null when the station has no non-HLS variant —
  /// those stations cannot be cast.
  ///
  /// A TV station is the exception: its HLS carries the picture, which a
  /// Chromecast or Google TV plays (a speaker can't show it anyway).
  ({String url, String type})? _pickCastStream(Station station) {
    final streams = Utils.getStationStreamObjects(station.rawStationData);
    if (streams.isEmpty) return null;

    if (station.isTv) {
      final hls = streams.where((s) => (s['url'] ?? '').isNotEmpty);
      final video = hls.firstWhere((s) => s['type'] == 'HLS',
          orElse: () => hls.isEmpty ? const {} : hls.first);
      final url = video['url'];
      if (url != null && url.isNotEmpty) {
        return (url: url, type: video['type'] ?? 'HLS');
      }
    }

    for (final s in streams) {
      final type = s['type'];
      final url = s['url'];
      if (type != null && type != 'HLS' && (url?.isNotEmpty ?? false)) {
        return (url: url!, type: type);
      }
    }

    _log('No non-HLS stream for ${station.title}, station cannot be cast');
    return null;
  }

  /// Convert a CDN image URL from WebP to JPEG and increase size for Cast.
  /// CDN format: https://cdn.radiocrestin.ro/?url=...&w=250&f=webp&max_age=...
  /// Cast needs: JPEG format, 480px width for TV display.
  String _castImageUrl(String url) {
    if (url.isEmpty) return url;
    if (!url.contains('cdn.radiocrestin.ro')) return url;

    // Replace WebP with JPEG and increase width to 480
    var castUrl = url
        .replaceAll('&f=webp', '&f=jpeg')
        .replaceAll('&f=avif', '&f=jpeg')
        .replaceAll('&w=250', '&w=480')
        .replaceAll('&w=100', '&w=480');

    // If no format was specified, add JPEG
    if (!castUrl.contains('&f=')) {
      castUrl += '&f=jpeg';
    }
    // If no width was specified, add 480
    if (!castUrl.contains('&w=')) {
      castUrl += '&w=480';
    }

    return castUrl;
  }

  String _guessContentType(String url) {
    final lower = url.toLowerCase();
    if (lower.contains('.m3u8') || lower.contains('hls')) {
      return 'application/x-mpegURL';
    }
    if (lower.contains('.aac')) return 'audio/aac';
    if (lower.contains('.ogg')) return 'audio/ogg';
    return 'audio/mpeg';
  }

  /// Adds tracking parameters to the Cast stream URL.
  /// The sender platform (ios/android) is included so we can distinguish
  /// which device initiated the Cast session.
  String _addCastTrackingParams(String url) {
    final senderPlatform = Platform.isIOS ? 'ios' : 'android';
    final uri = Uri.parse(url);
    final queryParams = Map<String, String>.from(uri.queryParameters);
    queryParams['ref'] = 'radio-crestin-chromecast-$senderPlatform';
    queryParams['s'] = globals.deviceId;
    return uri.replace(queryParameters: queryParams).toString();
  }

  void dispose() {
    _lifecycleListener?.dispose();
    stopDiscovery();
    _devicesSubscription?.cancel();
    _sessionSubscription?.cancel();
    _mediaStatusSubscription?.cancel();
    devices.close();
    isCasting.close();
    connectionState.close();
    castPlayerState.close();
    connectedDeviceName.close();
  }
}
