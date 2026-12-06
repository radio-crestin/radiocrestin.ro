import 'dart:async';

import 'package:flutter/material.dart';
import 'package:media_kit/media_kit.dart';

import '../services/video_playback_service.dart';
import 'video_overlay_controls.dart';

/// The row under an inline video: the quality selector on the left and the
/// fullscreen button on the right, so the picture itself stays clean.
class VideoToolbar extends StatelessWidget {
  const VideoToolbar({
    super.key,
    required this.videoService,
    required this.fullscreen,
  });

  final VideoPlaybackService videoService;
  final VideoFullscreenHandle fullscreen;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        VideoQualityButton(videoService: videoService),
        const Spacer(),
        IconButton(
          tooltip: 'Ecran complet',
          color: Theme.of(context).colorScheme.onSurface,
          onPressed: fullscreen.enter,
          icon: const Icon(Icons.fullscreen_rounded),
        ),
      ],
    );
  }
}

/// The quality in use ("Auto", "720p"), which opens the list of the
/// stream's qualities. Shown only when the stream offers more than one.
class VideoQualityButton extends StatefulWidget {
  const VideoQualityButton({super.key, required this.videoService});

  final VideoPlaybackService videoService;

  @override
  State<VideoQualityButton> createState() => _VideoQualityButtonState();
}

class _VideoQualityButtonState extends State<VideoQualityButton> {
  final List<StreamSubscription<dynamic>> _subs = [];
  late List<VideoQuality> _qualities;
  late VideoTrack _selected;

  @override
  void initState() {
    super.initState();
    final service = widget.videoService;
    _qualities = distinctVideoQualities(service.videoTracks);
    _selected = service.selectedVideoTrack;
    _subs.add(service.videoTracksStream.listen((tracks) {
      if (mounted) setState(() => _qualities = distinctVideoQualities(tracks));
    }));
    _subs.add(service.selectedVideoTrackStream.listen((track) {
      if (mounted) setState(() => _selected = track);
    }));
  }

  @override
  void dispose() {
    for (final s in _subs) {
      s.cancel();
    }
    super.dispose();
  }

  /// "Auto" while the player adapts; otherwise the chosen track's height.
  String get _label {
    final height = _selected.h;
    if (_selected.id == 'auto' || height == null) return 'Auto';
    return '${height}p';
  }

  Future<void> _open() async {
    final chosen = await showVideoQualitySheet(
      context,
      qualities: _qualities,
      selectedId: _selected.id,
    );
    if (chosen != null) await widget.videoService.setVideoQuality(chosen);
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 150),
      child: _qualities.length < 2
          ? const SizedBox.shrink(key: ValueKey('no-quality'))
          : Tooltip(
              key: const ValueKey('quality'),
              message: 'Calitate video',
              child: TextButton.icon(
                style: TextButton.styleFrom(
                  foregroundColor: Theme.of(context).colorScheme.onSurface,
                ),
                onPressed: _open,
                icon: const Icon(Icons.high_quality_rounded),
                label: Text(_label),
              ),
            ),
    );
  }
}
