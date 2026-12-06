import 'package:dpad/dpad.dart';
import 'package:flutter/material.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../../services/analytics_service.dart';
import '../tv_theme.dart';
import '../tv_youtube_link.dart';

/// Shows a recent song's YouTube search over the TV player. Back closes it.
Future<void> showTvYoutubeSearch(
  BuildContext context, {
  required String title,
  required String artist,
}) {
  return showGeneralDialog<void>(
    context: context,
    barrierColor: Colors.black.withValues(alpha: 0.9),
    // Named so PostHog records a `$screen` for it, as for the pages.
    routeSettings: const RouteSettings(name: '/youtube-search'),
    transitionDuration: const Duration(milliseconds: 250),
    // A short rise instead of the default fade: a full-screen fade costs a
    // low-end TV's GPU every frame. The barrier still darkens smoothly.
    transitionBuilder: (context, animation, _, child) => SlideTransition(
      position: Tween(begin: const Offset(0, 0.04), end: Offset.zero).animate(
          CurvedAnimation(parent: animation, curve: Curves.fastOutSlowIn)),
      child: child,
    ),
    pageBuilder: (context, _, __) =>
        TvYoutubeSearchSheet(title: title, artist: artist),
  );
}

/// A recent song on YouTube, laid out as Apple TV's: on the left the song
/// and a button that opens its search in the YouTube app, on the right a
/// QR code that opens it on the phone. The link itself is never written.
class TvYoutubeSearchSheet extends StatefulWidget {
  const TvYoutubeSearchSheet({
    super.key,
    required this.title,
    required this.artist,
  });

  final String title;
  final String artist;

  @override
  State<TvYoutubeSearchSheet> createState() => _TvYoutubeSearchSheetState();
}

enum _OpenStatus { opening, failed }

class _TvYoutubeSearchSheetState extends State<TvYoutubeSearchSheet> {
  _OpenStatus? _status;

  Future<void> _openInYoutube() async {
    setState(() => _status = _OpenStatus.opening);
    final opened = await TvYoutubeLink.openSearch(
        title: widget.title, artist: widget.artist);
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'tv_song_youtube_open',
      'song_name': widget.title,
      'opened': opened,
    });
    if (mounted) setState(() => _status = opened ? null : _OpenStatus.failed);
  }

  @override
  Widget build(BuildContext context) {
    final url =
        TvYoutubeLink.search(title: widget.title, artist: widget.artist);
    return Material(
      type: MaterialType.transparency,
      child: Center(
        child: Padding(
          padding: const EdgeInsets.all(TvSpacing.xxl),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Flexible(
                child: _SongDetails(
                  title: widget.title,
                  artist: widget.artist,
                  status: _status,
                  onOpen: _openInYoutube,
                ),
              ),
              const SizedBox(width: 64),
              _PhoneCode(url: url.toString(), title: widget.title),
            ],
          ),
        ),
      ),
    );
  }
}

/// The left column: what is searched, the button and how opening went.
class _SongDetails extends StatelessWidget {
  const _SongDetails({
    required this.title,
    required this.artist,
    required this.status,
    required this.onOpen,
  });

  final String title;
  final String artist;
  final _OpenStatus? status;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 440),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const _Heading(),
          const SizedBox(height: TvSpacing.md),
          Text(
            title,
            style: TvTypography.displayMedium,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
          ),
          if (artist.isNotEmpty) ...[
            const SizedBox(height: TvSpacing.xs),
            Text(
              artist,
              style: TvTypography.title.copyWith(color: TvColors.textSecondary),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
          ],
          const SizedBox(height: TvSpacing.lg),
          Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              _OpenButton(onOpen: onOpen),
              const SizedBox(width: TvSpacing.md),
              // Back closes it too; the button says so.
              _CloseButton(onClose: () => Navigator.of(context).pop()),
            ],
          ),
          const SizedBox(height: TvSpacing.md),
          _StatusLine(status: status),
        ],
      ),
    );
  }
}

/// The YouTube mark and "Caută pe YouTube", as a playlist's YouTube item
/// is labelled on the TV.
class _Heading extends StatelessWidget {
  const _Heading();

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Icon(Icons.smart_display_rounded,
            color: TvColors.primary, size: 36),
        const SizedBox(width: TvSpacing.sm),
        Text(
          'Caută pe YouTube',
          style: TvTypography.headline.copyWith(
            color: TvColors.textSecondary,
            fontSize: 18,
          ),
        ),
      ],
    );
  }
}

/// The pink "Deschide în YouTube" pill, focused when the sheet opens.
class _OpenButton extends StatelessWidget {
  const _OpenButton({required this.onOpen});

  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    return DpadFocusable(
      autofocus: true,
      onSelect: onOpen,
      builder: FocusEffects.scaleWithBorder(
        scale: 1.06,
        borderColor: Colors.white,
        borderWidth: 3,
        borderRadius: BorderRadius.circular(28),
      ),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 14),
        decoration: BoxDecoration(
          color: TvColors.primary,
          borderRadius: BorderRadius.circular(28),
        ),
        child: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.open_in_new_rounded, size: 22, color: Colors.white),
            SizedBox(width: 10),
            Text(
              'Deschide în YouTube',
              style: TextStyle(
                color: Colors.white,
                fontSize: 18,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// "Închide", a bordered capsule beside the pink one, as Apple TV's.
class _CloseButton extends StatelessWidget {
  const _CloseButton({required this.onClose});

  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    return DpadFocusable(
      onSelect: onClose,
      builder: FocusEffects.scaleWithBorder(
        scale: 1.06,
        borderColor: Colors.white,
        borderWidth: 3,
        borderRadius: BorderRadius.circular(28),
      ),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 14),
        decoration: BoxDecoration(
          color: const Color(0x26FFFFFF),
          borderRadius: BorderRadius.circular(28),
          border: Border.all(color: const Color(0x4DFFFFFF)),
        ),
        child: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.close_rounded, size: 22, color: Colors.white),
            SizedBox(width: 10),
            Text(
              'Închide',
              style: TextStyle(
                color: Colors.white,
                fontSize: 18,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// How opening went, in a line held at the same height whether it says
/// something or not, so nothing moves.
class _StatusLine extends StatelessWidget {
  const _StatusLine({required this.status});

  final _OpenStatus? status;

  @override
  Widget build(BuildContext context) {
    final message = switch (status) {
      _OpenStatus.opening => 'Se deschide în YouTube…',
      _OpenStatus.failed => 'Nu am putut deschide YouTube. Instalează '
          'aplicația YouTube sau scanează codul.',
      null => '',
    };
    return SizedBox(
      height: 44,
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 250),
        layoutBuilder: (current, previous) => Stack(
          alignment: Alignment.topLeft,
          children: [...previous, if (current != null) current],
        ),
        child: Text(
          message,
          key: ValueKey(status),
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: TvTypography.body.copyWith(
            fontSize: 15,
            fontWeight: FontWeight.w500,
            color: status == _OpenStatus.failed
                ? Colors.amber
                : TvColors.textSecondary,
          ),
        ),
      ),
    );
  }
}

/// The right column: the code on a white plate (scanners need the
/// contrast) and what scanning it does.
class _PhoneCode extends StatelessWidget {
  const _PhoneCode({required this.url, required this.title});

  final String url;
  final String title;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 240,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Semantics(
            label: 'Cod QR pentru căutarea „$title” pe YouTube',
            child: Container(
              padding: const EdgeInsets.all(TvSpacing.md),
              decoration: BoxDecoration(
                color: Colors.white,
                borderRadius: BorderRadius.circular(TvSpacing.radiusLg),
              ),
              child: QrImageView(
                data: url,
                size: 180,
                padding: EdgeInsets.zero,
                backgroundColor: Colors.white,
              ),
            ),
          ),
          const SizedBox(height: TvSpacing.md),
          Text(
            'Scanează cu telefonul',
            style: TvTypography.title.copyWith(
              fontSize: 17,
              fontWeight: FontWeight.w600,
            ),
          ),
          const SizedBox(height: TvSpacing.xs),
          Text(
            'Se deschide căutarea în YouTube',
            textAlign: TextAlign.center,
            style: TvTypography.body.copyWith(fontSize: 14),
          ),
        ],
      ),
    );
  }
}
