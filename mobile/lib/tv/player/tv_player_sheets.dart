import 'package:flutter/material.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../../services/share_service.dart';
import '../../types/Station.dart';
import '../tv_theme.dart';
import '../widgets/tv_sheet.dart';

/// "Distribuie postul": a QR code the phone scans to open the station's
/// page, as Apple TV's `ShareSheet`. With the listener's personal link the
/// friends who open it are counted.
Future<void> showTvShareSheet(BuildContext context, Station station) {
  final String slug = station.slug;
  final url = ShareLinkCache.read()?.generateShareUrl(stationSlug: slug) ??
      'https://www.radiocrestin.ro/$slug';
  return showTvSheet(
    context,
    barrier: const Color(0xD9000000),
    builder: (context) => TvSheetPanel(
      width: 380,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Text(
            'Distribuie postul',
            style: TextStyle(
                color: Colors.white, fontSize: 20, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 4),
          Text(
            station.title as String,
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
              semanticsLabel: 'Cod QR pentru ${station.title}: $url',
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
