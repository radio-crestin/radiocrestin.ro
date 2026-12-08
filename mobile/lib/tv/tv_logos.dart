import 'dart:async';

import 'package:flutter/scheduler.dart';
import 'package:flutter/widgets.dart';

import '../services/image_retry_signal.dart';
import '../types/Station.dart';
import 'widgets/tv_artwork.dart';

/// Every station's logo, downloaded and decoded ahead once the list has
/// come, one at a time between frames, and kept decoded: any station shows
/// its logo on the press's own frame ([TvArtwork]), whichever way it is
/// picked (the user: "make sure to preload all the station thumbnails ...
/// the goal is to make it very fast").
///
/// A logo kept decoded at the cards' width takes a quarter of a megabyte at
/// most. One that fails is tried again when the internet comes back.
class TvLogos {
  TvLogos._();

  static final instance = TvLogos._();

  /// How long one logo may take before the next one goes ahead.
  static const _patience = Duration(seconds: 20);

  final _kept = <ImageProvider, _Kept>{};
  final _waiting = <ImageProvider>{};
  final _failed = <ImageProvider>{};
  List<Station> _stations = const [];
  bool _decoding = false;
  StreamSubscription<void>? _retries;

  /// Keeps the logos of the stations [stations] lists: the list when it
  /// comes, and the stations it gains.
  StreamSubscription<List<Station>> follow(Stream<List<Station>> stations) {
    _retries ??= ImageRetrySignal.stream.listen((_) => _retryFailed());
    return stations.listen(_keep);
  }

  /// Whether [station]'s logo is decoded and kept.
  bool isReady(Station station) {
    final logo = TvArtwork.logo(station);
    return logo != null && (_kept[logo]?.isDecoded ?? false);
  }

  void _keep(List<Station> stations) {
    _stations = stations;
    for (final station in stations) {
      final logo = TvArtwork.logo(station);
      if (logo == null || _kept.containsKey(logo) || _failed.contains(logo)) {
        continue;
      }
      _waiting.add(logo);
    }
    unawaited(_decodeWaiting());
  }

  void _retryFailed() {
    _failed.clear();
    _keep(_stations);
  }

  Future<void> _decodeWaiting() async {
    if (_decoding) return;
    _decoding = true;
    try {
      while (_waiting.isNotEmpty) {
        // Between frames, after what the screen asked for. Not idle: the
        // playing bars and the sliding song lines animate all the time,
        // and idle tasks wait for every animation to end.
        await SchedulerBinding.instance.scheduleTask(() {}, Priority.animation);
        final logo = _waiting.first;
        _waiting.remove(logo);
        await _decode(logo);
      }
    } finally {
      _decoding = false;
    }
  }

  Future<void> _decode(ImageProvider logo) async {
    final kept = _kept[logo] = _Kept(logo.resolve(ImageConfiguration.empty));
    final decoded =
        await kept.decoded.timeout(_patience, onTimeout: () => false);
    if (decoded) return;
    _kept.remove(logo)?.dispose();
    _failed.add(logo);
  }
}

/// A logo's stream, listened to for as long as the app runs: the image
/// cache keeps a picture someone listens to, whatever else it holds.
class _Kept {
  _Kept(this._stream) {
    _stream.addListener(_listener);
  }

  final ImageStream _stream;
  final _done = Completer<bool>();
  bool isDecoded = false;

  late final _listener = ImageStreamListener(
    (image, _) {
      // The stream keeps its own copy.
      image.dispose();
      isDecoded = true;
      if (!_done.isCompleted) _done.complete(true);
    },
    onError: (error, stackTrace) {
      if (!_done.isCompleted) _done.complete(false);
    },
  );

  Future<bool> get decoded => _done.future;

  void dispose() => _stream.removeListener(_listener);
}
