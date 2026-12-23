import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../../utils.dart';

/// A station's picture on Android TV, shown at once: its logo first (every
/// logo is decoded ahead, `TvLogos`), then the song's picture, or a
/// playlist item's, painted over it once it has loaded. No grey square
/// while it loads, and nothing moves when it comes (the user: "preload all
/// the station thumbnails and display it until the song thumbnail is
/// loaded, the goal is to make it very fast").
///
/// A new song keeps the last one's picture until its own has loaded. Where
/// another station takes the same place, key it by station: the new one
/// starts from its own logo, never from the last one's song.
class TvArtwork extends StatefulWidget {
  const TvArtwork({
    super.key,
    required this.station,
    this.itemPicture,
    this.pixels = cardPixels,
  });

  final Station station;

  /// A playlist item's picture, in place of the song's.
  final String? itemPicture;

  /// How wide the picture over the logo is decoded, and asked of the image
  /// CDN: the cards' width, or more for a large picture.
  final int pixels;

  /// The cards' decoding width, the logo's on every screen: one decoded
  /// logo serves them all.
  static const cardPixels = 256;

  /// A song's picture changes with the song; a logo stays.
  static const _songMaxAge = Duration(minutes: 10);

  /// How long a picture takes to come over the logo, or over the song's
  /// before it.
  static const _fade = Duration(milliseconds: 250);

  /// [station]'s logo as every TV screen decodes it; null without one.
  static ImageProvider? logo(Station station) {
    final url = Utils.getStationLogoUrl(station.rawStationData);
    return url.isEmpty ? null : _decoded(url, cardPixels);
  }

  /// What comes over the logo once loaded: [itemPicture], else the song's
  /// picture, else, wider than the cards, the logo sharper; null for the
  /// logo alone.
  static ImageProvider? picture(
    Station station, {
    String? itemPicture,
    int pixels = cardPixels,
  }) {
    if (itemPicture != null && itemPicture.isNotEmpty) {
      return _decoded(itemPicture, pixels);
    }
    final raw = station.rawStationData;
    // The song's, unless the connection saves data: then the logo.
    final url = Utils.getStationThumbnailUrl(raw);
    final isLogo = url == Utils.getStationLogoUrl(raw);
    if (url.isEmpty || (isLogo && pixels <= cardPixels)) return null;
    return _decoded(Utils.withCdnWidth(url, pixels), pixels,
        maxAge: isLogo ? null : _songMaxAge);
  }

  /// Downloaded once to the disk cache, decoded at most [pixels] wide (a
  /// smaller picture keeps its size).
  static ImageProvider _decoded(String url, int pixels, {Duration? maxAge}) =>
      ResizeImage(
        ExtendedNetworkImageProvider(url, cache: true, cacheMaxAge: maxAge),
        width: pixels,
        allowUpscaling: false,
      );

  @override
  State<TvArtwork> createState() => _TvArtworkState();
}

class _TvArtworkState extends State<TvArtwork>
    with SingleTickerProviderStateMixin {
  /// Fades the picture shown in, over the logo or over [_before].
  late final _fadeIn =
      AnimationController(vsync: this, duration: TvArtwork._fade, value: 1)
        ..addStatusListener(_onFade);

  /// The picture over the logo, loaded.
  _Picture? _shown;

  /// The picture [_shown] replaced, under it while it fades in.
  _Picture? _before;

  /// The next picture, on its way: [_shown] stays until it has loaded.
  _Picture? _coming;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _follow();
  }

  @override
  void didUpdateWidget(TvArtwork oldWidget) {
    super.didUpdateWidget(oldWidget);
    _follow();
  }

  @override
  void dispose() {
    for (final picture in [_shown, _before, _coming]) {
      picture?.dispose();
    }
    _fadeIn.dispose();
    super.dispose();
  }

  /// Loads the picture the station has now, unless it shows or comes.
  void _follow() {
    final next = TvArtwork.picture(widget.station,
        itemPicture: widget.itemPicture, pixels: widget.pixels);
    if (next != null &&
        (next == _shown?.provider || next == _coming?.provider)) {
      return;
    }
    _coming?.dispose();
    _coming = null;
    if (next == null) {
      _showLogoAlone();
      return;
    }
    final coming = _coming = _Picture(next);
    coming.load(createLocalImageConfiguration(context),
        (synchronously) => _arrived(coming, synchronously));
  }

  void _showLogoAlone() {
    if (_shown == null) return;
    _shown?.dispose();
    _before?.dispose();
    _shown = _before = null;
    _fadeIn.value = 1;
  }

  /// [picture] has loaded: it comes over the logo, or over the picture
  /// before it; at once when it was decoded already.
  void _arrived(_Picture picture, bool synchronously) {
    // An animated picture's next frame: painted in place of the last.
    if (picture == _shown || picture == _before) {
      if (mounted) setState(() {});
      return;
    }
    if (picture != _coming) return;
    _coming = null;
    _before?.dispose();
    _before = synchronously ? null : _shown;
    if (synchronously) _shown?.dispose();
    _shown = picture;
    if (synchronously) {
      _fadeIn.value = 1;
    } else {
      _fadeIn.forward(from: 0);
    }
    if (mounted) setState(() {});
  }

  void _onFade(AnimationStatus status) {
    if (status != AnimationStatus.completed || _before == null) return;
    setState(() {
      _before?.dispose();
      _before = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final logo = TvArtwork.logo(widget.station);
    final before = _before?.image;
    final shown = _shown?.image;
    return Stack(
      fit: StackFit.expand,
      children: [
        if (logo == null)
          const _NoLogo()
        else
          Image(
            image: logo,
            fit: BoxFit.cover,
            gaplessPlayback: true,
            filterQuality: FilterQuality.medium,
            errorBuilder: (context, error, stackTrace) => const _NoLogo(),
          ),
        if (before != null) _Painted(image: before),
        // Painted with an alpha as it fades in, never through a layer.
        if (shown != null) _Painted(image: shown, opacity: _fadeIn),
      ],
    );
  }
}

class _Painted extends StatelessWidget {
  const _Painted({required this.image, this.opacity});

  final ImageInfo image;
  final Animation<double>? opacity;

  @override
  Widget build(BuildContext context) {
    return RawImage(
      image: image.image,
      scale: image.scale,
      fit: BoxFit.cover,
      filterQuality: FilterQuality.medium,
      opacity: opacity,
    );
  }
}

/// A picture over the logo: listened to while it is kept, which keeps it
/// decoded in the image cache.
class _Picture {
  _Picture(this.provider);

  final ImageProvider provider;
  ImageStream? _stream;
  ImageStreamListener? _listener;

  /// The picture, once loaded.
  ImageInfo? image;

  void load(ImageConfiguration configuration,
      void Function(bool synchronously) arrived) {
    final stream = _stream = provider.resolve(configuration);
    final listener = _listener = ImageStreamListener(
      (image, synchronously) {
        this.image?.dispose();
        this.image = image;
        arrived(synchronously);
      },
      // The logo stays.
      onError: (error, stackTrace) {},
    );
    stream.addListener(listener);
  }

  void dispose() {
    if (_listener case final listener?) _stream?.removeListener(listener);
    image?.dispose();
    image = null;
  }
}

/// The app's own mark, for a station without a logo (or one that failed).
class _NoLogo extends StatelessWidget {
  const _NoLogo();

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) => ColoredBox(
        color: const Color(0xFFF2F2F2),
        child: Padding(
          padding: EdgeInsets.all(constraints.biggest.shortestSide * 0.2),
          child: Image.asset('assets/icons/ic_logo_filled.png',
              fit: BoxFit.contain, filterQuality: FilterQuality.medium),
        ),
      ),
    );
  }
}
