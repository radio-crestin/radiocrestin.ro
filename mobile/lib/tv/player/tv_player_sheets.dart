import 'package:flutter/material.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../../services/share_service.dart';
import '../../types/Station.dart';
import '../tv_theme.dart';
import '../widgets/tv_sheet.dart';

/// "Distribuie melodia": a QR code the phone scans to open the song heard
/// on the station, on the station's page; "Distribuie postul" without a
/// song. As Apple TV's `ShareSheet`. With the listener's personal link the
/// friends who open it are counted. The link is the one of the moment the
/// sheet opens: it does not change under the phone's camera.
Future<void> showTvShareSheet(BuildContext context, Station station) {
  final String slug = station.slug;
  final songId = station.shareableSongId;
  final url = ShareLinkCache.read()
          ?.generateShareUrl(stationSlug: slug, songId: songId) ??
      stationPageUrl(slug, songId: songId);
  final song = songId == null
      ? null
      : (title: station.songTitle.trim(), artist: station.songArtist.trim());
  return showTvSheet(
    context,
    barrier: const Color(0xD9000000),
    builder: (context) => TvSheetPanel(
      width: 380,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            song == null ? 'Distribuie postul' : 'Distribuie melodia',
            style: const TextStyle(
                color: Colors.white, fontSize: 20, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 4),
          if (song != null) ...[
            Text(
              song.title,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              textAlign: TextAlign.center,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 15,
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 2),
          ],
          Text(
            [if (song != null) song.artist, station.title as String]
                .where((part) => part.isNotEmpty)
                .join(' · '),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(color: TvColors.textSecondary, fontSize: 13),
          ),
          const SizedBox(height: 16),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(12),
            ),
            child: QrImageView(
              data: url,
              size: 180,
              padding: EdgeInsets.zero,
              // The address is never written: only TalkBack reads it.
              semanticsLabel:
                  'Cod QR pentru ${song?.title ?? station.title}: $url',
            ),
          ),
          const SizedBox(height: 12),
          const Text(
            'Scanează codul cu telefonul pentru a deschide linkul',
            textAlign: TextAlign.center,
            style: TextStyle(color: TvColors.textSecondary, fontSize: 12),
          ),
          const SizedBox(height: 16),
          TvDoneButton(
            isOnlyControl: true,
            onPressed: () => Navigator.of(context).pop(),
          ),
        ],
      ),
    ),
  );
}
