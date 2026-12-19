import 'dart:ui' as ui;

import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

/// A full-screen picture that fades in over the last one when [url]
/// changes, in [fade].
///
/// The new picture is painted with an alpha (`RawImage.opacity`), never
/// through an opacity layer: a full-screen layer costs a low-end Android
/// TV box most of a frame. The last picture stays under it until the new
/// one is whole. [opacity] fades the whole picture in or out the same
/// way, for the resting screens.
class TvGalleryPicture extends StatefulWidget {
  const TvGalleryPicture({
    super.key,
    required this.url,
    this.fade = const Duration(milliseconds: 1600),
    this.opacity,
  });

  final String? url;
  final Duration fade;
  final Animation<double>? opacity;

  @override
  State<TvGalleryPicture> createState() => _TvGalleryPictureState();
}

class _TvGalleryPictureState extends State<TvGalleryPicture> {
  String? _under;

  @override
  void didUpdateWidget(TvGalleryPicture old) {
    super.didUpdateWidget(old);
    if (old.url != widget.url) _under = old.url;
  }

  @override
  Widget build(BuildContext context) {
    final url = widget.url;
    return Stack(
      fit: StackFit.expand,
      children: [
        if (_under != null)
          _Picture(
              key: ValueKey('under-$_under'),
              url: _under!,
              fade: Duration.zero,
              opacity: widget.opacity),
        if (url != null)
          _Picture(
            key: ValueKey(url),
            url: url,
            fade: _under == null ? Duration.zero : widget.fade,
            opacity: widget.opacity,
            onShown: () {
              if (mounted && _under != null) setState(() => _under = null);
            },
          ),
      ],
    );
  }
}

class _Picture extends StatelessWidget {
  const _Picture({
    super.key,
    required this.url,
    required this.fade,
    this.opacity,
    this.onShown,
  });

  final String url;
  final Duration fade;
  final Animation<double>? opacity;
  final VoidCallback? onShown;

  @override
  Widget build(BuildContext context) {
    return ExtendedImage.network(
      url,
      cache: true,
      fit: BoxFit.cover,
      gaplessPlayback: true,
      loadStateChanged: (state) {
        final image = state.extendedImageInfo?.image;
        if (state.extendedImageLoadState != LoadState.completed ||
            image == null) {
          return const SizedBox.shrink();
        }
        return _FadeIn(
            image: image, fade: fade, opacity: opacity, onShown: onShown);
      },
    );
  }
}

class _FadeIn extends StatefulWidget {
  const _FadeIn({
    required this.image,
    required this.fade,
    this.opacity,
    this.onShown,
  });

  final ui.Image image;
  final Duration fade;
  final Animation<double>? opacity;
  final VoidCallback? onShown;

  @override
  State<_FadeIn> createState() => _FadeInState();
}

class _FadeInState extends State<_FadeIn> with SingleTickerProviderStateMixin {
  late final AnimationController _in =
      AnimationController(vsync: this, duration: widget.fade);
  late final Animation<double> _alpha = widget.opacity == null
      ? _in
      : _Product(_in, widget.opacity!);

  @override
  void initState() {
    super.initState();
    if (widget.fade == Duration.zero) {
      _in.value = 1;
    } else {
      _in.forward().whenComplete(() => widget.onShown?.call());
    }
  }

  @override
  void dispose() {
    _in.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return RawImage(
      image: widget.image,
      fit: BoxFit.cover,
      filterQuality: FilterQuality.medium,
      opacity: _alpha,
    );
  }
}

/// Two animations multiplied: the picture's own fade and the screen's.
class _Product extends CompoundAnimation<double> {
  _Product(Animation<double> first, Animation<double> next)
      : super(first: first, next: next);

  @override
  double get value => first.value * next.value;
}
