import 'dart:async';
import 'dart:developer' as developer;

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:get_it/get_it.dart';

import '../appAudioHandler.dart';
import '../types/Station.dart';
import '../types/playlist_item.dart';
import 'playlist_controller.dart';

/// Keeps Android TV's "Continue watching" row (Watch Next) in step with the
/// playlist items the listener stops partway through: a sermon, an album
/// track, a video. A press on the entry opens the app on the item where
/// they stopped (`radiocrestin://<slug>?item=<id>&t=<seconds>`).
///
/// An item counts once it has played [_startedAfter] and until
/// [_endMargin] before its end; played to the end, its entry goes. The
/// entry moves when the listener pauses, leaves the app, goes to another
/// item or station, and every minute while it plays. YouTube clips are left
/// out: they can't be resumed at a moment. Native side: `TvChannelManager`.
class TvWatchNextService {
  static const _channel = MethodChannel('com.radiocrestin.tv_channels');

  static const _startedAfter = Duration(seconds: 30);
  static const _endMargin = Duration(seconds: 30);
  static const _whilePlaying = Duration(minutes: 1);

  final _audio = GetIt.instance<AppAudioHandler>();
  final _playlist = GetIt.instance<PlaylistController>();
  final List<StreamSubscription<Object?>> _subscriptions = [];
  AppLifecycleListener? _lifecycle;
  Timer? _ticker;

  /// The item playing, its station, and how far it got.
  _Watched? _watched;

  void initialize() {
    _subscriptions
      ..add(_playlist.currentItem.stream.listen(_onItem))
      ..add(_playlist.position.stream.listen((at) => _watched?.at = at))
      ..add(_playlist.duration.stream.listen((d) => _watched?.length = d))
      ..add(_audio.playbackState.stream
          .map((state) => state.playing)
          .distinct()
          .listen((playing) {
        if (!playing) _save(_watched);
      }));
    _lifecycle = AppLifecycleListener(onHide: () => _save(_watched));
    _ticker = Timer.periodic(_whilePlaying, (_) {
      if (_audio.playbackState.value.playing) _save(_watched);
    });
  }

  /// Another item, or none: the one before keeps where it stopped.
  void _onItem(PlaylistItem? item) {
    if (item?.id == _watched?.item.id) return;
    _save(_watched);
    final station = _audio.currentStation.valueOrNull;
    _watched = item != null && station != null && _canResume(item)
        ? _Watched(station, item, length: _playlist.duration.value)
        : null;
  }

  static bool _canResume(PlaylistItem item) =>
      item.type == PlaylistItemType.audio ||
      item.type == PlaylistItemType.video;

  void _save(_Watched? watched) {
    final length = watched?.length;
    if (watched == null || length == null || length <= Duration.zero) return;
    if (watched.at >= length - _endMargin) {
      _send('removeWatchNext', watched.entryId, key: '${watched.entryId}-end');
    } else if (watched.at >= _startedAfter) {
      _send('publishWatchNext', watched.toEntry(),
          key: '${watched.entryId}-${watched.at.inSeconds}');
    }
  }

  /// The last entry sent: a pause and the item's end often save the same
  /// moment twice.
  String? _lastSent;

  void _send(String method, Object arguments, {required String key}) {
    if (key == _lastSent) return;
    _lastSent = key;
    unawaited(_invoke(method, arguments));
  }

  static Future<void> _invoke(String method, Object arguments) async {
    try {
      await _channel.invokeMethod(method, arguments);
    } catch (e) {
      // No activity to reach (the radio plays on without the screen).
      developer.log('$method failed: $e', name: 'TvWatchNextService');
    }
  }

  void dispose() {
    for (final subscription in _subscriptions) {
      subscription.cancel();
    }
    _lifecycle?.dispose();
    _ticker?.cancel();
  }
}

class _Watched {
  _Watched(this.station, this.item, {this.length});

  final Station station;
  final PlaylistItem item;
  Duration at = Duration.zero;
  Duration? length;

  String get entryId => 'playlist-item-${item.id}';

  Map<String, Object?> toEntry() {
    final String slug = station.slug;
    return {
      'id': entryId,
      'title': item.title,
      'description': station.title as String,
      'posterUrl': item.thumbnailUrl ?? station.thumbnailUrl,
      'isVideo': item.type == PlaylistItemType.video,
      'positionMs': at.inMilliseconds,
      'durationMs': length!.inMilliseconds,
      'intentUri': 'radiocrestin://$slug?item=${item.id}&t=${at.inSeconds}',
    };
  }
}
