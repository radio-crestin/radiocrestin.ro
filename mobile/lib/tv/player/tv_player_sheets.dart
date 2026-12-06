import 'package:flutter/material.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../../services/share_service.dart';
import '../../types/Station.dart';
import '../ambient/tv_ambient_settings.dart';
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
              semanticsLabel: 'Cod QR pentru ${station.title}',
            ),
          ),
          const SizedBox(height: 12),
          const Text(
            'Scanează codul cu telefonul pentru a deschide linkul',
            textAlign: TextAlign.center,
            style: TextStyle(color: TvColors.textSecondary, fontSize: 12),
          ),
          const SizedBox(height: 16),
          TvPillButton(
            label: 'Închide',
            autofocus: true,
            onPressed: () => Navigator.of(context).pop(),
          ),
        ],
      ),
    ),
  );
}

/// "Moduri de noapte": a screen that darkens after 10 s without a press,
/// and a sleep timer, each a line of choices; "Gata" closes it, as Back
/// does. Apple TV's `NightModesSheet`.
Future<void> showTvNightModesSheet(BuildContext context) {
  return showTvSheet(
    context,
    builder: (context) => const TvSheetPanel(width: 640, child: _NightModes()),
  );
}

class _NightModes extends StatelessWidget {
  const _NightModes();

  @override
  Widget build(BuildContext context) {
    final modes = TvNightModes.instance;
    return ListenableBuilder(
      listenable: modes,
      builder: (context, _) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const TvSheetHeading(title: 'Moduri de noapte'),
          const SizedBox(height: 16),
          _Section(
            title: 'Ecran întunecat',
            explanation: 'După ${TvNightModes.dimDelay.inSeconds} secunde '
                'fără să apeși vreun buton, ecranul se întunecă; o apăsare '
                'îl luminează.',
            choices: [
              TvPillButton(
                label: 'Oprit',
                isChosen: !modes.dimsScreen,
                onPressed: () => modes.setDimsScreen(false),
              ),
              TvPillButton(
                label: 'Pornit',
                isChosen: modes.dimsScreen,
                onPressed: () => modes.setDimsScreen(true),
              ),
            ],
          ),
          const SizedBox(height: 16),
          _Section(
            title: 'Somn',
            explanation: _sleepExplanation(modes),
            choices: [
              for (final minutes in TvNightModes.sleepChoices)
                TvPillButton(
                  label: tvDelayLabel(Duration(minutes: minutes)),
                  isChosen: modes.sleepMinutes == minutes,
                  autofocus: modes.sleepMinutes == minutes,
                  onPressed: () => modes.setSleep(minutes),
                ),
            ],
          ),
          const SizedBox(height: 20),
          TvPillButton(
            label: 'Gata',
            onPressed: () => Navigator.of(context).pop(),
          ),
        ],
      ),
    );
  }

  static String _sleepExplanation(TvNightModes modes) {
    final at = modes.sleepsAt;
    if (at == null) {
      return 'După cât timp se oprește redarea și ecranul se stinge.';
    }
    final time = '${at.hour.toString().padLeft(2, '0')}:'
        '${at.minute.toString().padLeft(2, '0')}';
    return 'Redarea se oprește și ecranul se stinge la $time.';
  }
}

class _Section extends StatelessWidget {
  const _Section({
    required this.title,
    required this.explanation,
    required this.choices,
  });

  final String title;
  final String explanation;
  final List<Widget> choices;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title,
            style: const TextStyle(
                color: Colors.white,
                fontSize: 15,
                fontWeight: FontWeight.w700)),
        const SizedBox(height: 4),
        Text(explanation,
            style:
                const TextStyle(color: TvColors.textSecondary, fontSize: 12)),
        const SizedBox(height: 10),
        Wrap(spacing: 8, runSpacing: 8, children: choices),
      ],
    );
  }
}
