import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_airplay/flutter_airplay.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:radio_crestin/theme.dart';

import '../services/video_playback_service.dart';
import '../utils.dart';

/// Enters landscape immersive chrome for media_kit fullscreen — mirrors the
/// inline YouTube fullscreen pattern so both video kinds behave identically.
Future<void> enterVideoFullscreenChrome() async {
  await SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
  await SystemChrome.setPreferredOrientations(const [
    DeviceOrientation.landscapeLeft,
    DeviceOrientation.landscapeRight,
  ]);
}

/// Restores portrait + edge-to-edge chrome when leaving media_kit fullscreen.
Future<void> exitVideoFullscreenChrome() async {
  await SystemChrome.setEnabledSystemUIMode(
    SystemUiMode.edgeToEdge,
    overlays: SystemUiOverlay.values,
  );
  await SystemChrome.setPreferredOrientations(const [
    DeviceOrientation.portraitUp,
  ]);
}

/// Small "● LIVE" pill shown over live TV video.
class LivePill extends StatelessWidget {
  const LivePill({super.key, this.compact = false});

  final bool compact;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: compact ? 7 : 8,
        vertical: compact ? 3 : 4,
      ),
      decoration: BoxDecoration(
        color: Colors.black.withValues(alpha: 0.55),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: compact ? 6 : 7,
            height: compact ? 6 : 7,
            decoration: const BoxDecoration(
              color: AppColors.offline,
              shape: BoxShape.circle,
            ),
          ),
          SizedBox(width: compact ? 5 : 6),
          Text(
            'În direct',
            style: TextStyle(
              color: Colors.white,
              fontWeight: FontWeight.w800,
              fontSize: compact ? 10 : 11,
              letterSpacing: 0.8,
              height: 1.0,
            ),
          ),
        ],
      ),
    );
  }
}

/// Subtle "🎧 Doar audio" pill shown when video content fell back to audio-only
/// playback (the decoder couldn't render a picture). Mirrors [LivePill]'s dark
/// translucent styling so it reads as an unobtrusive status badge.
class AudioOnlyChip extends StatelessWidget {
  const AudioOnlyChip({super.key, this.compact = false});

  final bool compact;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: compact ? 7 : 9,
        vertical: compact ? 3 : 4,
      ),
      decoration: BoxDecoration(
        color: Colors.black.withValues(alpha: 0.55),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.headphones_rounded,
              size: compact ? 11 : 13, color: Colors.white),
          SizedBox(width: compact ? 4 : 5),
          Text(
            'Doar audio',
            style: TextStyle(
              color: Colors.white,
              fontWeight: FontWeight.w700,
              fontSize: compact ? 10 : 11,
              letterSpacing: 0.3,
              height: 1.0,
            ),
          ),
        ],
      ),
    );
  }
}

/// The controls over the picture, told whether they show in full screen
/// and how to enter or leave it.
typedef VideoOverlayBuilder = Widget Function(
  BuildContext context,
  bool isFullscreen,
  VoidCallback toggleFullscreen,
);

/// Opens a [PlayerVideoSurface]'s full-screen view from a button outside
/// it.
///
/// Two surfaces may briefly coexist (a page rebuilding around the video);
/// the one built last attaches itself here.
class VideoFullscreenHandle {
  Future<void> Function()? _enter;

  /// Opens the full-screen view of the attached surface, if any.
  Future<void> enter() async => _enter?.call();

  void _attach(Future<void> Function() enter) => _enter = enter;

  /// Lets go of [enter] unless a newer surface has attached since.
  void _detach(Future<void> Function() enter) {
    if (_enter == enter) _enter = null;
  }
}

/// The video of the current source, with a buffering overlay and an
/// optional LIVE pill for live TV.
///
/// On the iPhone the picture is iOS's own (`NativeVideoView`, an
/// AVPlayerLayer); elsewhere media_kit's `Video` draws the engine's
/// [VideoController]. Either way the picture stays the same widget across
/// videos: the next one shows in place.
class PlayerVideoSurface extends StatefulWidget {
  const PlayerVideoSurface({
    super.key,
    required this.videoService,
    this.fullscreen,
    this.showLivePill = false,
    this.fit = BoxFit.contain,
    this.borderRadius = const BorderRadius.all(Radius.circular(12)),
    this.overlay,
    this.airPlayArtworkUrl,
  });

  final VideoPlaybackService videoService;

  /// Shown dimmed behind "Se redă pe …" while the video plays on AirPlay.
  final String? airPlayArtworkUrl;

  /// Opens this surface's full-screen view from outside.
  final VideoFullscreenHandle? fullscreen;
  final bool showLivePill;
  final BoxFit fit;
  final BorderRadius borderRadius;

  /// The controls over the picture (e.g. [VideoOverlayControls]), inline
  /// and in full screen. With them, buffering and the LIVE pill are
  /// theirs; the bare surface (none) shows its own.
  final VideoOverlayBuilder? overlay;

  @override
  State<PlayerVideoSurface> createState() => _PlayerVideoSurfaceState();
}

class _PlayerVideoSurfaceState extends State<PlayerVideoSurface> {
  final _videoKey = GlobalKey<VideoState>();

  /// This surface as built last: the iPhone's full-screen page follows it
  /// (the next item's title and controls). Not disposed: the page may
  /// still listen while it closes after this surface.
  late final _current = ValueNotifier<PlayerVideoSurface>(widget);

  /// The iPhone's full-screen page, while it shows.
  Route<void>? _fullscreenRoute;

  @override
  void initState() {
    super.initState();
    widget.fullscreen?._attach(_enterFullscreen);
  }

  @override
  void didUpdateWidget(PlayerVideoSurface oldWidget) {
    super.didUpdateWidget(oldWidget);
    _current.value = widget;
    if (oldWidget.fullscreen != widget.fullscreen) {
      oldWidget.fullscreen?._detach(_enterFullscreen);
      widget.fullscreen?._attach(_enterFullscreen);
    }
  }

  @override
  void dispose() {
    widget.fullscreen?._detach(_enterFullscreen);
    // The video left the page (a radio plays now): its full screen too.
    final route = _fullscreenRoute;
    if (route != null && route.isActive) {
      route.navigator?.removeRoute(route);
      unawaited(exitVideoFullscreenChrome());
    }
    super.dispose();
  }

  Future<void> _enterFullscreen() async {
    if (!widget.videoService.usesNativeView) {
      return _videoKey.currentState?.enterFullscreen();
    }
    if (_fullscreenRoute != null) return;
    await enterVideoFullscreenChrome();
    if (!mounted) return;
    final route = _fullscreenRoute = PageRouteBuilder<void>(
      pageBuilder: (context, _, __) => ValueListenableBuilder(
        valueListenable: _current,
        builder: (context, surface, _) =>
            _NativeFullscreenPage(surface: surface),
      ),
      transitionDuration: Duration.zero,
      reverseTransitionDuration: Duration.zero,
    );
    await Navigator.of(context, rootNavigator: true).push(route);
    _fullscreenRoute = null;
    await exitVideoFullscreenChrome();
  }

  @override
  Widget build(BuildContext context) {
    final overlay = widget.overlay;
    return ClipRRect(
      borderRadius: widget.borderRadius,
      child: ColoredBox(
        color: Colors.black,
        child: Stack(
          fit: StackFit.expand,
          children: [
            if (widget.videoService.usesNativeView)
              _NativePicture(
                surface: widget,
                controls: overlay == null
                    ? null
                    : Builder(
                        builder: (context) =>
                            overlay(context, false, _enterFullscreen),
                      ),
              )
            else
              _MediaKitPicture(surface: widget, videoKey: _videoKey),
            // Bare surface only: buffering spinner + LIVE pill. With an
            // overlay these are its own (avoids double-rendering).
            if (overlay == null)
              StreamBuilder<bool>(
                stream: widget.videoService.bufferingStream,
                initialData: widget.videoService.isBuffering,
                builder: (context, snapshot) => snapshot.data == true
                    ? const _SurfaceSpinner()
                    : const SizedBox.shrink(),
              ),
            if (overlay == null && widget.showLivePill)
              const Positioned(top: 8, left: 8, child: LivePill()),
          ],
        ),
      ),
    );
  }
}

/// The iPhone's picture: iOS draws it, under the AirPlay notice and the
/// [controls].
class _NativePicture extends StatelessWidget {
  const _NativePicture({required this.surface, this.controls});

  final PlayerVideoSurface surface;
  final Widget? controls;

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        const NativeVideoView(),
        _AirPlayPlaceholder(
          videoService: surface.videoService,
          artworkUrl: surface.airPlayArtworkUrl,
        ),
        if (controls != null) controls!,
      ],
    );
  }
}

/// The iPhone's full-screen view: the same picture, sideways, with the
/// controls in their full-screen form. Its chrome is set by whoever pushes
/// it ([enterVideoFullscreenChrome]).
class _NativeFullscreenPage extends StatelessWidget {
  const _NativeFullscreenPage({required this.surface});

  final PlayerVideoSurface surface;

  @override
  Widget build(BuildContext context) {
    final overlay = surface.overlay;
    return Material(
      color: Colors.black,
      child: _NativePicture(
        surface: surface,
        controls: overlay == null
            ? null
            : Builder(
                builder: (context) =>
                    overlay(context, true, () => Navigator.of(context).pop()),
              ),
      ),
    );
  }
}

/// media_kit's picture of the engine's [VideoController], with the
/// controls media_kit also runs inside its own full-screen route.
class _MediaKitPicture extends StatelessWidget {
  const _MediaKitPicture({required this.surface, required this.videoKey});

  final PlayerVideoSurface surface;
  final GlobalKey<VideoState> videoKey;

  @override
  Widget build(BuildContext context) {
    final service = surface.videoService;
    final overlay = surface.overlay;
    return FutureBuilder<VideoController?>(
      future: service.ensureInitialized(),
      builder: (context, snapshot) {
        final controller = snapshot.data ?? service.controller;
        if (controller == null) return const _SurfaceSpinner();
        return Video(
          key: videoKey,
          controller: controller,
          // Under the controls, which keep working on AirPlay.
          controls: (state) => Stack(
            fit: StackFit.expand,
            children: [
              _AirPlayPlaceholder(
                videoService: service,
                artworkUrl: surface.airPlayArtworkUrl,
              ),
              if (overlay != null)
                Builder(
                  builder: (context) => isFullscreen(context)
                      ? overlay(context, true, () => exitFullscreen(context))
                      : overlay(context, false, state.enterFullscreen),
                ),
            ],
          ),
          fit: surface.fit,
          fill: Colors.black,
          onEnterFullscreen: enterVideoFullscreenChrome,
          onExitFullscreen: exitVideoFullscreenChrome,
        );
      },
    );
  }
}

/// What the phone shows while the video plays on an Apple TV over AirPlay:
/// the AirPlay sign and the device's name, on black.
class _AirPlayPlaceholder extends StatelessWidget {
  const _AirPlayPlaceholder({required this.videoService, this.artworkUrl});

  final VideoPlaybackService videoService;
  final String? artworkUrl;

  @override
  Widget build(BuildContext context) {
    return StreamBuilder<bool>(
      stream: videoService.onAirPlayStream,
      initialData: videoService.isOnAirPlay,
      builder: (context, snapshot) {
        return AnimatedSwitcher(
          duration: const Duration(milliseconds: 250),
          child: snapshot.data == true
              ? _AirPlayNotice(
                  key: const ValueKey('airplay'),
                  artworkUrl: artworkUrl,
                )
              : const SizedBox.shrink(key: ValueKey('phone')),
        );
      },
    );
  }
}

class _AirPlayNotice extends StatelessWidget {
  const _AirPlayNotice({super.key, this.artworkUrl});

  final String? artworkUrl;

  /// "Se redă pe Dormitor"; iOS sometimes names the route only "AirPlay".
  static String _where(String? routeName) =>
      routeName == null || routeName == 'AirPlay'
          ? 'Se redă prin AirPlay'
          : 'Se redă pe $routeName';

  @override
  Widget build(BuildContext context) {
    final route = AirPlayRouteState.instance;
    final artwork = artworkUrl;
    return ColoredBox(
      color: Colors.black,
      child: Stack(
        fit: StackFit.expand,
        children: [
          if (artwork != null && artwork.isNotEmpty) ...[
            Utils.displayImage(artwork, cache: true, cacheWidth: 600),
            // Dims the artwork under the text.
            const ColoredBox(color: Color(0x99000000)),
          ],
          _notice(route),
        ],
      ),
    );
  }

  Widget _notice(AirPlayRouteState route) {
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(Icons.airplay_rounded, color: Colors.white, size: 40),
          const SizedBox(height: 10),
          StreamBuilder<String?>(
            stream: route.routeNameStream,
            initialData: route.routeName,
            builder: (context, snapshot) => Text(
              _where(snapshot.data),
              textAlign: TextAlign.center,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 15,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _SurfaceSpinner extends StatelessWidget {
  const _SurfaceSpinner();

  @override
  Widget build(BuildContext context) {
    return const Center(
      child: SizedBox(
        width: 34,
        height: 34,
        child: CircularProgressIndicator(
          strokeWidth: 2.5,
          valueColor: AlwaysStoppedAnimation(AppColors.primary),
        ),
      ),
    );
  }
}
