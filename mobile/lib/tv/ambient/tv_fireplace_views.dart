import 'dart:async';

import 'package:flutter/material.dart';
import 'package:media_kit_video/media_kit_video.dart';

import '../widgets/tv_corner_menu.dart';
import '../widgets/tv_menu.dart';
import 'tv_fireplace.dart';
import 'tv_gallery_picture.dart';

/// The landscape picture behind a screen, or, while the fireplace burns,
/// the fire's video under it: the picture fades out over the fire once its
/// first frame is on screen, and back in when the fire is put out.
///
/// While the fire's file waits to take its stream's place, the file's
/// picture lies under the stream's, so the switch shows no black frame
/// (`TvFireplaceVideo`).
///
/// The picture fades painted with an alpha and the dim is a painted
/// colour, never an opacity layer over the video (see `CLAUDE.md`).
class TvFireplaceBackdrop extends StatefulWidget {
  const TvFireplaceBackdrop({
    super.key,
    required this.pictureUrl,
    this.pictureDim = 0.62,
    this.fireDim = 0.5,
  });

  final String? pictureUrl;

  /// The black laid over the picture, and over the fire, for the text.
  final double pictureDim;
  final double fireDim;

  @override
  State<TvFireplaceBackdrop> createState() => _TvFireplaceBackdropState();
}

class _TvFireplaceBackdropState extends State<TvFireplaceBackdrop>
    with SingleTickerProviderStateMixin {
  final _fireplace = TvFireplace.instance;

  /// How far the fire shows through the picture, 0 to 1.
  late final _fireIn = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 800));
  late final _pictureShown = ReverseAnimation(_fireIn);

  /// The fire's video in the tree: from its lighting until its fade out
  /// ends.
  VideoController? _shown;

  /// The file's picture under [_shown], until the stream's loop ends.
  VideoController? _incoming;

  @override
  void initState() {
    super.initState();
    _fireplace.addListener(_onFireplace);
    _onFireplace();
  }

  @override
  void dispose() {
    _fireplace.removeListener(_onFireplace);
    _fireIn.dispose();
    super.dispose();
  }

  void _onFireplace() {
    final controller = _fireplace.isShowing ? _fireplace.videoController : null;
    final incoming =
        controller == null ? null : _fireplace.incomingVideoController;
    if (incoming != _incoming) setState(() => _incoming = incoming);
    if (controller != null) {
      if (_shown != controller) setState(() => _shown = controller);
      unawaited(_fadeInOnceShown(controller));
    } else if (_shown != null) {
      _fireIn.reverse().whenComplete(() {
        if (mounted && !_fireplace.isShowing) setState(() => _shown = null);
      });
    }
  }

  Future<void> _fadeInOnceShown(VideoController controller) async {
    try {
      await controller.waitUntilFirstFrameRendered
          .timeout(const Duration(seconds: 5));
    } catch (_) {
      // Shown anyway: the picture must not hide a fire that burns.
    }
    if (mounted && _shown == controller) unawaited(_fireIn.forward());
  }

  @override
  Widget build(BuildContext context) {
    final controller = _shown;
    return Stack(
      fit: StackFit.expand,
      children: [
        // Keyed: the file's picture, once it takes the stream's place,
        // keeps its surface.
        for (final video in [_incoming, controller])
          if (video != null)
            Video(
              key: ObjectKey(video),
              controller: video,
              controls: NoVideoControls,
              fit: BoxFit.cover,
              fill: Colors.black,
            ),
        TvGalleryPicture(url: widget.pictureUrl, opacity: _pictureShown),
        AnimatedBuilder(
          animation: _fireIn,
          builder: (context, _) {
            final dim = widget.pictureDim +
                (widget.fireDim - widget.pictureDim) * _fireIn.value;
            return TweenAnimationBuilder<double>(
              tween: Tween(end: dim),
              duration: const Duration(milliseconds: 600),
              builder: (context, alpha, _) =>
                  ColoredBox(color: Colors.black.withValues(alpha: alpha)),
            );
          },
        ),
      ],
    );
  }
}

/// The fireplace's row in the menu under Settings, as Apple TV's
/// `FireplaceMenuRow`: its name says what a press does, "Pornește
/// șemineul" or "Oprește șemineul" (the user: "make sure the label is like
/// porneste semineul, opreste semineul"); while the fire's files download,
/// how far along, with a spinner; once they failed, a press tries again.
/// Shown while Settings' "Șemineu în meniu" is on, unless a video plays.
class TvFireplaceMenuRow extends StatelessWidget {
  const TvFireplaceMenuRow({
    super.key,
    required this.focusNode,
    required this.onArrow,
  });

  final FocusNode focusNode;
  final KeyEventResult Function(TraversalDirection to) onArrow;

  /// What a press does.
  static String title({required bool isOn, required TvFireplaceFiles files}) {
    if (!isOn) return 'Pornește șemineul';
    return files == TvFireplaceFiles.failed
        ? 'Reîncearcă șemineul'
        : 'Oprește șemineul';
  }

  /// How the fire's files are while it burns: downloading, failed.
  static String? detail(TvFireplace fireplace, {required bool isOn}) {
    if (!isOn) return null;
    return switch (fireplace.files) {
      TvFireplaceFiles.downloading =>
        'Se descarcă · ${tvPercent(fireplace.downloadProgress)}',
      TvFireplaceFiles.failed => 'Nu s-a descărcat',
      _ => null,
    };
  }

  @override
  Widget build(BuildContext context) {
    final settings = TvFireplaceSettings.instance;
    final fireplace = TvFireplace.instance;
    return ListenableBuilder(
      listenable: Listenable.merge([settings, fireplace]),
      builder: (context, _) {
        final isOn = settings.isOn;
        final files = fireplace.files;
        return TvCornerMenuRow(
          focusNode: focusNode,
          icon: isOn && files != TvFireplaceFiles.failed
              ? Icons.local_fire_department_rounded
              : Icons.local_fire_department_outlined,
          title: title(isOn: isOn, files: files),
          detail: detail(fireplace, isOn: isOn),
          isLoading: isOn && files == TvFireplaceFiles.downloading,
          // Lit while it streams too: the fire shows.
          isOn: isOn && files.firePlays,
          onPressed: () => isOn && files == TvFireplaceFiles.failed
              ? fireplace.retryNow()
              : settings.toggle(),
          onArrow: onArrow,
        );
      },
    );
  }
}

/// "Sunet șemineu", under the fire's row while it is lit, as Apple TV's
/// `FireplaceSoundMenuRow` (the user: "the firecracker sound can be
/// configured by tapping on the quick setting of semineu"): a press lists
/// its levels, the one set checked, the same value as Settings' "Sunet
/// șemineu"; on the right, the level now.
class TvFireplaceSoundMenuRow extends StatelessWidget {
  const TvFireplaceSoundMenuRow({
    super.key,
    required this.focusNode,
    required this.onArrow,
  });

  final FocusNode focusNode;
  final KeyEventResult Function(TraversalDirection to) onArrow;

  /// A crossed speaker while it is off, more waves as it gets louder.
  static IconData icon(TvFireplaceSoundLevel level) => switch (level) {
        TvFireplaceSoundLevel.off => Icons.volume_off_rounded,
        TvFireplaceSoundLevel.quiet => Icons.volume_mute_rounded,
        TvFireplaceSoundLevel.medium => Icons.volume_down_rounded,
        TvFireplaceSoundLevel.loud => Icons.volume_up_rounded,
      };

  @override
  Widget build(BuildContext context) {
    final settings = TvFireplaceSettings.instance;
    return ListenableBuilder(
      listenable: settings,
      builder: (context, _) => TvCornerMenuRow(
        focusNode: focusNode,
        icon: icon(settings.soundLevel),
        title: 'Sunet șemineu',
        detail: settings.soundLevel.label,
        onPressed: () => _chooseLevel(context),
        onArrow: onArrow,
      ),
    );
  }

  static void _chooseLevel(BuildContext context) {
    final settings = TvFireplaceSettings.instance;
    showTvMenu(context, title: 'Sunet șemineu', items: [
      for (final level in TvFireplaceSoundLevel.values)
        TvMenuItem(
          label: level.label,
          icon: icon(level),
          isChecked: settings.soundLevel == level,
          onSelect: () => settings.setSoundLevel(level),
        ),
    ]);
  }
}

/// "42%".
String tvPercent(double fraction) => '${(fraction * 100).round()}%';

/// The fire's credit on the resting screen, in place of the picture's:
/// "Video: … · Pexels".
String? tvFireplaceCredit() {
  final fireplace = TvFireplace.instance;
  final video = fireplace.shown;
  if (!fireplace.isShowing || video == null || video.author.isEmpty) {
    return null;
  }
  final source = video.sourceName;
  return source == null
      ? 'Video: ${video.author}'
      : 'Video: ${video.author} · $source';
}
