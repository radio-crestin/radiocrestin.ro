import 'package:dpad/dpad.dart';
import 'package:flutter/material.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../../utils/song_youtube_link.dart';
import '../tv_theme.dart';

/// Shows a recent song on YouTube over the TV player: its own video when it
/// has one ([youtubeUrl]), else its search. Back closes it.
Future<void> showTvYoutubeSearch(
  BuildContext context, {
  required String title,
  required String artist,
  required String? youtubeUrl,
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
    pageBuilder: (context, _, __) => TvYoutubeSearchSheet(
        title: title, artist: artist, youtubeUrl: youtubeUrl),
  );
}

/// A recent song on YouTube, laid out as Apple TV's: on the left the song
/// and "Închide", on the right a QR code that opens it on the phone ([link]):
/// the song's own video when it has one, else its search, and the heading
/// says which. The link itself is never written.
///
/// No button opens the song in the TV's YouTube app: YouTube's TV app
/// could not be shown to land on a search's results (on the emulator it
/// doesn't run at all), and Apple TV's opened on its home, so it went there
/// too.
class TvYoutubeSearchSheet extends StatelessWidget {
  const TvYoutubeSearchSheet({
    super.key,
    required this.title,
    required this.artist,
    required this.youtubeUrl,
  });

  final String title;
  final String artist;

  /// The song's own video; null for a song without one.
  final String? youtubeUrl;

  /// What the QR code opens.
  SongYoutubeLink get link => SongYoutubeLink(
        youtubeUrl: youtubeUrl,
        searchQuery:
            SongYoutubeLink.titleAndArtist(title: title, artist: artist),
      );

  @override
  Widget build(BuildContext context) {
    final link = this.link;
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
                    title: title, artist: artist, heading: link.label),
              ),
              const SizedBox(width: 64),
              _PhoneCode(link: link, title: title),
            ],
          ),
        ),
      ),
    );
  }
}

/// The left column: what the code opens, the song, and "Închide".
class _SongDetails extends StatelessWidget {
  const _SongDetails({
    required this.title,
    required this.artist,
    required this.heading,
  });

  final String title;
  final String artist;
  final String heading;

  @override
  Widget build(BuildContext context) {
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 440),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _Heading(label: heading),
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
          _DoneButton(onDone: () => Navigator.of(context).pop()),
        ],
      ),
    );
  }
}

/// The YouTube mark and what the code opens, as a playlist's YouTube item
/// is labelled on the TV: "Deschide pe YouTube" for the song's own video,
/// "Caută pe YouTube" for its search.
class _Heading extends StatelessWidget {
  const _Heading({required this.label});

  final String label;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Icon(Icons.smart_display_rounded,
            color: TvColors.primary, size: 36),
        const SizedBox(width: TvSpacing.sm),
        Text(
          label,
          style: TvTypography.headline.copyWith(
            color: TvColors.textSecondary,
            fontSize: 18,
          ),
        ),
      ],
    );
  }
}

/// "Închide", a bordered capsule, as Apple TV's search sheet ends, focused when the
/// sheet opens; Back closes the sheet too.
class _DoneButton extends StatelessWidget {
  const _DoneButton({required this.onDone});

  final VoidCallback onDone;

  @override
  Widget build(BuildContext context) {
    return DpadFocusable(
      autofocus: true,
      onSelect: onDone,
      builder: FocusEffects.scaleWithBorder(
        scale: 1.06,
        borderColor: Colors.white,
        borderWidth: 3,
        borderRadius: BorderRadius.circular(28),
      ),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 14),
        decoration: BoxDecoration(
          color: const Color(0x26FFFFFF),
          borderRadius: BorderRadius.circular(28),
          border: Border.all(color: const Color(0x4DFFFFFF)),
        ),
        child: const Text(
          'Închide',
          style: TextStyle(
            color: Colors.white,
            fontSize: 18,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
    );
  }
}

/// The right column: the code on a white plate (scanners need the
/// contrast) and what scanning it does.
class _PhoneCode extends StatelessWidget {
  const _PhoneCode({required this.link, required this.title});

  final SongYoutubeLink link;
  final String title;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 240,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Semantics(
            label: link.isVideo
                ? 'Cod QR pentru videoclipul „$title” pe YouTube'
                : 'Cod QR pentru căutarea „$title” pe YouTube',
            child: Container(
              padding: const EdgeInsets.all(TvSpacing.md),
              decoration: BoxDecoration(
                color: Colors.white,
                borderRadius: BorderRadius.circular(TvSpacing.radiusLg),
              ),
              child: QrImageView(
                data: link.uri.toString(),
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
            link.isVideo
                ? 'Se deschide videoclipul în YouTube'
                : 'Se deschide căutarea în YouTube',
            textAlign: TextAlign.center,
            style: TvTypography.body.copyWith(fontSize: 14),
          ),
        ],
      ),
    );
  }
}
