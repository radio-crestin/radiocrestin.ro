import 'dart:async';

import 'package:flutter/material.dart';
import 'package:media_kit_video/media_kit_video.dart';

import '../tv_theme.dart';
import '../widgets/tv_corner_button.dart';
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

/// The fireplace's button in a top right corner, two states: the fire
/// lit (a filled pink flame) or out. Shown once Settings' "Șemineu" is on.
/// While the fire's files download it spins, its name saying how far; a
/// download that failed says so, and a press tries again.
class TvFireplaceButton extends StatelessWidget {
  const TvFireplaceButton({
    super.key,
    required this.focusNode,
    required this.onArrow,
  });

  final FocusNode focusNode;
  final KeyEventResult Function(TraversalDirection to) onArrow;

  /// What it says under it: what burns, or what a press does.
  static String name({required bool isOn}) =>
      isOn ? 'Șemineu pornit' : 'Pornește șemineul';

  /// The name while lit depends on its files: downloading, failed.
  static String nameFor(TvFireplace fireplace, {required bool isOn}) {
    if (!isOn) return name(isOn: false);
    return switch (fireplace.files) {
      TvFireplaceFiles.downloading =>
        'Se descarcă șemineul · ${tvPercent(fireplace.downloadProgress)}',
      TvFireplaceFiles.failed => 'Nu s-a descărcat · Reîncearcă',
      _ => name(isOn: true),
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
        final burns = isOn && files != TvFireplaceFiles.failed;
        return TvCornerButton(
          focusNode: focusNode,
          icon: burns
              ? Icons.local_fire_department_rounded
              : Icons.local_fire_department_outlined,
          name: nameFor(fireplace, isOn: isOn),
          tint: isOn && files.firePlays ? TvColors.primary : null,
          isLoading: isOn && files == TvFireplaceFiles.downloading,
          onPressed: () => isOn && files == TvFireplaceFiles.failed
              ? fireplace.retryNow()
              : settings.toggle(),
          onArrow: onArrow,
        );
      },
    );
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
