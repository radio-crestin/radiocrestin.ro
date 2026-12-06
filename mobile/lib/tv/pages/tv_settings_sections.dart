import 'package:flutter/material.dart';

import '../ambient/tv_ambient_settings.dart';
import '../widgets/tv_sheet.dart';
import 'tv_settings_rows.dart';
import 'tv_settings_sheets.dart';

/// Any change to the settings a section shows.
final _settingsChanges =
    Listenable.merge([TvAmbientSettings.instance, TvNightModes.instance]);

/// A group of Settings in a modal of its own, opened from its row on the
/// page, as Apple TV's Settings sections (`SettingsView.sectionSheet`).
enum TvSettingsSection { night, screensaver, verse, legal }

/// "21:00 – 06:00", or "Oprit".
String tvNightHoursLabel(TvNightModes night) => night.hasNightHours
    ? '${tvHourLabel(night.nightStart)} – ${tvHourLabel(night.nightEnd)}'
    : 'Oprit';

/// How dark the night hours make the resting screen, in words.
String tvNightDimLabel(double level) => level < 0.3
    ? 'Ușoară'
    : level < 0.45
        ? 'Medie'
        : level < 0.6
            ? 'Puternică'
            : 'Foarte puternică';

/// Opens [section]'s modal: its rows and note, the first row in focus,
/// and "Gata" across the bottom. A row's choices, or a legal text, open
/// over it, which stays underneath; Back closes each in turn.
Future<void> showTvSettingsSection(
    BuildContext context, TvSettingsSection section) {
  return showTvSheet<void>(
    context,
    builder: (context) => TvSheetPanel(
      // Apple TV's 900 points, halved.
      width: 450,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _SectionGroup(section),
          TvDoneButton(
            fillsWidth: true,
            onPressed: () => Navigator.of(context).pop(),
          ),
        ],
      ),
    ),
  );
}

class _SectionGroup extends StatelessWidget {
  const _SectionGroup(this.section);

  final TvSettingsSection section;

  @override
  Widget build(BuildContext context) => switch (section) {
        TvSettingsSection.night => const _NightGroup(),
        TvSettingsSection.screensaver => const _ScreensaverGroup(),
        TvSettingsSection.verse => const _VerseGroup(),
        TvSettingsSection.legal => const _LegalGroup(),
      };
}

class _NightGroup extends StatelessWidget {
  const _NightGroup();

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _settingsChanges,
      builder: (context, _) {
        final night = TvNightModes.instance;
        return TvSettingsGroup('Mod de noapte',
            footer: _nightFooter(night),
            rows: [
              TvSettingsRow('Orele de noapte', Icons.nights_stay_rounded,
                  tvNightHoursLabel(night),
                  autofocus: true, onPressed: () => _chooseNightHours(context)),
              if (night.hasNightHours) ...[
                TvSettingsRow('Începe la', Icons.wb_twilight_rounded,
                    tvHourLabel(night.nightStart),
                    onPressed: () => _chooseHour(context, start: true)),
                TvSettingsRow('Se termină la', Icons.wb_sunny_outlined,
                    tvHourLabel(night.nightEnd),
                    onPressed: () => _chooseHour(context, start: false)),
                TvSettingsRow('Întunecare', Icons.contrast_rounded,
                    tvNightDimLabel(night.nightDim),
                    onPressed: () => _chooseDim(context)),
              ],
            ]);
      },
    );
  }
}

class _ScreensaverGroup extends StatelessWidget {
  const _ScreensaverGroup();

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _settingsChanges,
      builder: (context, _) {
        final ambient = TvAmbientSettings.instance;
        return TvSettingsGroup('Ecran de repaus', rows: [
          TvSettingsRow('Pornește după', Icons.auto_awesome_rounded,
              tvDelayLabel(ambient.screensaverDelay),
              autofocus: true,
              onPressed: () => _chooseDelay(
                    context,
                    'Ecran de repaus',
                    'După cât timp fără să apeși vreun buton aplicația trece în '
                        'ecranul de repaus: imaginea, melodia și ora.',
                    TvAmbientSettings.screensaverChoices,
                    ambient.screensaverDelay,
                    ambient.setScreensaverDelay,
                  )),
          TvSettingsRow(
              'Schimbă imaginea de fundal',
              Icons.photo_library_outlined,
              tvDelayLabel(ambient.pictureInterval),
              onPressed: () => _chooseDelay(
                    context,
                    'Schimbă imaginea de fundal',
                    'La ce interval apare treptat o altă imagine.',
                    TvAmbientSettings.pictureChoices,
                    ambient.pictureInterval,
                    ambient.setPictureInterval,
                  )),
        ]);
      },
    );
  }
}

class _VerseGroup extends StatelessWidget {
  const _VerseGroup();

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _settingsChanges,
      builder: (context, _) {
        final ambient = TvAmbientSettings.instance;
        return TvSettingsGroup('Versetul zilei', rows: [
          TvSettingsRow('Arată versetul', Icons.menu_book_rounded,
              tvDelayLabel(ambient.verseDelay),
              autofocus: true,
              onPressed: () => _chooseDelay(
                    context,
                    'Arată versetul',
                    'Cât nu se ascultă nimic, după cât timp fără să apeși vreun '
                        'buton ecranul de repaus arată versetul zilei.',
                    TvAmbientSettings.verseChoices,
                    ambient.verseDelay,
                    ambient.setVerseDelay,
                  )),
          TvSettingsRow(
              'Fundal', Icons.image_outlined, ambient.verseBackground.label,
              onPressed: () => _chooseVerseBackground(context)),
        ]);
      },
    );
  }
}

class _LegalGroup extends StatelessWidget {
  const _LegalGroup();

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _settingsChanges,
      builder: (context, _) {
        return TvSettingsGroup('Legal', rows: [
          TvSettingsRow('Termeni și condiții', Icons.description_outlined, '',
              autofocus: true,
              onPressed: () => showTvLegalText(context,
                  title: 'Termeni și condiții',
                  url: 'https://www.radiocrestin.ro/terms-of-service/')),
          TvSettingsRow(
              'Politica de confidențialitate', Icons.shield_outlined, '',
              onPressed: () => showTvLegalText(context,
                  title: 'Politica de confidențialitate',
                  url: 'https://www.radiocrestin.ro/privacy-policy/')),
          TvSettingsRow('Site web', Icons.public_rounded, 'radiocrestin.ro',
              onPressed: () => showTvQrSheet(context,
                  title: 'Site web',
                  url: 'https://www.radiocrestin.ro',
                  caption:
                      'Scanează codul cu telefonul pentru a deschide linkul')),
        ]);
      },
    );
  }
}

String _nightFooter(TvNightModes night) => night.hasNightHours
    ? 'Între aceste ore ecranul de repaus e mai întunecat și apar doar '
        'imagini de noapte.'
    : 'Pornește-le ca ecranul să se întunece seara și să apară doar '
        'imagini de noapte.';

void _chooseNightHours(BuildContext context) => showTvChoiceSheet<bool>(
      context,
      title: 'Orele de noapte',
      explanation: 'Între orele alese ecranul de repaus e mai întunecat și '
          'apar doar imagini de noapte.',
      selected: TvNightModes.instance.hasNightHours,
      choices: const [TvChoice(true, 'Pornit'), TvChoice(false, 'Oprit')],
      onChoose: TvNightModes.instance.setHasNightHours,
    );

void _chooseHour(BuildContext context, {required bool start}) {
  final night = TvNightModes.instance;
  showTvChoiceSheet<int>(
    context,
    title: start ? 'Începe la' : 'Se termină la',
    explanation: 'Orele de noapte trec de miezul nopții.',
    selected: start ? night.nightStart : night.nightEnd,
    choices: [
      for (final hour
          in start ? TvNightModes.startChoices : TvNightModes.endChoices)
        TvChoice(hour, tvHourLabel(hour)),
    ],
    onChoose: start ? night.setNightStart : night.setNightEnd,
  );
}

void _chooseDim(BuildContext context) => showTvChoiceSheet<double>(
      context,
      title: 'Întunecare',
      explanation: 'Cât de întunecat e ecranul în orele de noapte.',
      selected: TvNightModes.instance.nightDim,
      choices: [
        for (final level in TvNightModes.dimLevels)
          TvChoice(level, tvNightDimLabel(level)),
      ],
      onChoose: TvNightModes.instance.setNightDim,
    );

void _chooseDelay(
  BuildContext context,
  String title,
  String explanation,
  List<int> choices,
  Duration current,
  ValueChanged<int> onChoose,
) =>
    showTvChoiceSheet<int>(
      context,
      title: title,
      explanation: explanation,
      selected: current.inSeconds,
      choices: [
        for (final seconds in choices)
          TvChoice(seconds, tvDelayLabel(Duration(seconds: seconds))),
      ],
      onChoose: onChoose,
    );

void _chooseVerseBackground(BuildContext context) =>
    showTvChoiceSheet<TvVerseBackground>(
      context,
      title: 'Fundalul versetului',
      explanation: 'Imaginea din spatele versetului zilei.',
      selected: TvAmbientSettings.instance.verseBackground,
      choices: [
        for (final v in TvVerseBackground.values)
          TvChoice(v, v.label, v.explanation),
      ],
      onChoose: TvAmbientSettings.instance.setVerseBackground,
    );
