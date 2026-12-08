import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import '../../services/analytics_service.dart';
import '../../services/home_display.dart';
import '../../services/station_data_service.dart';
import '../../services/station_filter.dart';
import '../ambient/tv_ambient_settings.dart';
import '../ambient/tv_fireplace.dart';
import '../ambient/tv_fireplace_views.dart' show tvPercent;
import '../widgets/tv_sheet.dart';
import 'tv_settings_rows.dart';
import 'tv_category_picker.dart';
import 'tv_settings_sheets.dart';
import 'tv_station_picker.dart';

/// Any change to the settings a section shows.
final _settingsChanges = Listenable.merge([
  TvAmbientSettings.instance,
  TvNightModes.instance,
  TvFireplaceSettings.instance,
  TvFireplace.instance,
]);

/// A group of Settings in a modal of its own, opened from its row on the
/// page, as Apple TV's Settings sections (`SettingsView.sectionSheet`).
enum TvSettingsSection {
  stations,
  categories,
  night,
  screensaver,
  verse,
  fireplace,
  legal,
}

/// "Pornit · Încet", "Oprit", "Ascuns", "Se descarcă · 40%".
String tvFireplaceLabel(TvFireplaceSettings fireplace) {
  if (tvFireplaceState(fireplace) case final state?) return state;
  final level = fireplace.soundLevel;
  return level == TvFireplaceSoundLevel.off
      ? 'Pornit'
      : 'Pornit · ${level.label}';
}

/// The fireplace's value when it is not simply burning: its row hidden,
/// the fire out, its files on their way, or their download failed.
String? tvFireplaceState(TvFireplaceSettings fireplace) {
  if (!fireplace.isAvailable) return 'Ascuns';
  if (!fireplace.isOn) return 'Oprit';
  final fire = TvFireplace.instance;
  return switch (fire.files) {
    TvFireplaceFiles.downloading =>
      'Se descarcă · ${tvPercent(fire.downloadProgress)}',
    TvFireplaceFiles.failed => 'Nu s-a descărcat',
    _ => null,
  };
}

String _fireplaceFooter(TvFireplaceSettings fireplace) {
  if (!fireplace.isAvailable) {
    return 'Ascuns, șemineul nu mai apare în meniul de sub Setări și '
        'focul rămâne stins.';
  }
  final fire = TvFireplace.instance;
  final files = fireplace.isOn ? fire.files : TvFireplaceFiles.idle;
  return switch (files) {
    TvFireplaceFiles.downloading => 'Focul se descarcă o singură dată pe '
        'televizor, apoi pornește de aici, fără internet.',
    TvFireplaceFiles.streaming => 'Focul vine acum de pe internet și se '
        'păstrează pe televizor (${tvPercent(fire.downloadProgress)}), '
        'apoi pornește de aici, fără internet.',
    TvFireplaceFiles.failed => 'Focul nu s-a putut descărca. Încercăm din '
        'nou peste câteva minute; „Reîncearcă șemineul”, în meniul de sub '
        'Setări, încearcă imediat.',
    _ => '„Pornește șemineul”, în meniul de sub Setări din colțul de sus, '
        'aprinde un foc de șemineu în locul imaginilor de fundal, cu '
        'trosnetul lui încet sub radio, doar cât cântă radioul; „Oprește '
        'șemineul” îl stinge.',
  };
}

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
        TvSettingsSection.stations => const _StationsGroup(),
        TvSettingsSection.categories => const _CategoriesGroup(),
        TvSettingsSection.night => const _NightGroup(),
        TvSettingsSection.screensaver => const _ScreensaverGroup(),
        TvSettingsSection.verse => const _VerseGroup(),
        TvSettingsSection.fireplace => const _FireplaceGroup(),
        TvSettingsSection.legal => const _LegalGroup(),
      };
}

/// "Șemineu", as Apple TV's: the fire on or off, and how loud it crackles.
class _FireplaceGroup extends StatelessWidget {
  const _FireplaceGroup();

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _settingsChanges,
      builder: (context, _) {
        final fireplace = TvFireplaceSettings.instance;
        return TvSettingsGroup('Șemineu',
            footer: _fireplaceFooter(fireplace),
            rows: [
              TvSettingsRow(
                  'Șemineu în meniu',
                  Icons.local_fire_department_outlined,
                  fireplace.isAvailable ? 'Afișat' : 'Ascuns',
                  autofocus: true, onPressed: () => _chooseFireplace(context)),
              if (fireplace.isAvailable)
                TvSettingsRow('Sunet șemineu', Icons.volume_down_rounded,
                    fireplace.soundLevel.label,
                    onPressed: () => _chooseFireplaceSound(context)),
            ]);
      },
    );
  }
}

void _chooseFireplace(BuildContext context) => showTvChoiceSheet<bool>(
      context,
      title: 'Șemineu în meniu',
      explanation: '„Pornește șemineul”, în meniul care se deschide sub '
          'Setări în colțul de sus al listei și al paginii postului, aprinde '
          'un foc de șemineu în spatele lor, în locul imaginilor de fundal; '
          '„Oprește șemineul” îl stinge.',
      selected: TvFireplaceSettings.instance.isAvailable,
      choices: const [TvChoice(true, 'Afișat'), TvChoice(false, 'Ascuns')],
      onChoose: TvFireplaceSettings.instance.setAvailable,
    );

void _chooseFireplaceSound(BuildContext context) =>
    showTvChoiceSheet<TvFireplaceSoundLevel>(
      context,
      title: 'Sunet șemineu',
      explanation: 'Cât de tare trosnește focul sub radio. Se aude doar cât '
          'cântă radioul.',
      selected: TvFireplaceSettings.instance.soundLevel,
      choices: [
        for (final level in TvFireplaceSoundLevel.values)
          TvChoice(level, level.label, level.explanation),
      ],
      onChoose: TvFireplaceSettings.instance.setSoundLevel,
    );

/// "Categorii", as Apple TV's: which categories the home screen shows,
/// and with "Ascunde unele" the list to pick them from.
class _CategoriesGroup extends StatelessWidget {
  const _CategoriesGroup();

  static StationDataService get _data =>
      GetIt.instance<StationDataService>();

  @override
  Widget build(BuildContext context) {
    return StreamBuilder<HomeDisplay>(
      stream: _data.homeDisplay.stream,
      initialData: _data.homeDisplay.value,
      builder: (context, snapshot) {
        final display = snapshot.data ?? const HomeDisplay();
        return TvSettingsGroup('Categorii',
            footer: _categoriesFooter(display.categories),
            rows: [
              TvSettingsRow('Ce categorii se văd', Icons.view_agenda_outlined,
                  display.categories.label,
                  autofocus: true,
                  onPressed: () => _chooseCategories(context, display)),
              if (display.categories == HomeCategories.hideSome)
                TvSettingsRow('Alege categoriile ascunse',
                    Icons.checklist_rounded,
                    '${display.hiddenCategories.length}',
                    onPressed: () => showTvCategoryPicker(context)),
            ]);
      },
    );
  }

  void _chooseCategories(BuildContext context, HomeDisplay display) =>
      showTvChoiceSheet<HomeCategories>(
        context,
        title: 'Categorii',
        explanation: 'Ce categorii apar pe ecranul principal. Alegerea '
            'rămâne pe acest televizor.',
        selected: display.categories,
        choices: [
          for (final c in HomeCategories.values)
            TvChoice(c, c.label, c.tvExplanation),
        ],
        onChoose: (categories) {
          AnalyticsService.instance.capture('button_clicked', {
            'button_name': 'home_categories',
            'categories': categories.name,
            'platform': 'android_tv',
          });
          _data.setHomeDisplay(
              _data.homeDisplay.value.copyWith(categories: categories));
        },
      );
}

String _categoriesFooter(HomeCategories categories) => switch (categories) {
      HomeCategories.all => 'Poți păstra doar „Pentru tine” sau „Favorite”, '
          'sau poți ascunde unele categorii.',
      HomeCategories.forYouOnly => 'Ecranul principal are un singur rând, '
          '„Pentru tine”, cu toate posturile.',
      HomeCategories.favoritesOnly =>
        'Ecranul principal are doar posturile tale favorite.',
      HomeCategories.hideSome => 'Categoriile ascunse nu mai apar pe ecranul '
          'principal; posturile lor rămân în celelalte.',
    };

/// The TV says "post", as Apple TV, where the phone says "stație".
extension TvHomeCategoriesWords on HomeCategories {
  String get tvExplanation => switch (this) {
        HomeCategories.all => 'Favorite, Pentru tine și toate categoriile.',
        HomeCategories.forYouOnly =>
          'Un singur rând, cu toate posturile în ordinea „Pentru tine”.',
        HomeCategories.favoritesOnly => 'Doar posturile tale favorite.',
        HomeCategories.hideSome => 'Alegi categoriile care nu se mai văd.',
      };
}

/// "Posturi afișate", as Apple TV's: which stations show, and, unless all
/// of them, the list to pick them from.
class _StationsGroup extends StatelessWidget {
  const _StationsGroup();

  static StationDataService get _data =>
      GetIt.instance<StationDataService>();

  @override
  Widget build(BuildContext context) {
    return StreamBuilder<StationFilter>(
      stream: _data.stationFilter.stream,
      initialData: _data.stationFilter.value,
      builder: (context, snapshot) {
        final filter = snapshot.data ?? const StationFilter();
        final hiding = filter.mode == StationFilterMode.hideSome;
        return TvSettingsGroup('Posturi afișate',
            footer: _stationsFooter(filter),
            rows: [
              TvSettingsRow('Ce posturi se văd', Icons.grid_view_rounded,
                  filter.mode.label,
                  autofocus: true,
                  onPressed: () => _chooseStationFilterMode(context, filter)),
              if (filter.mode != StationFilterMode.all)
                TvSettingsRow(
                    hiding
                        ? 'Alege posturile ascunse'
                        : 'Alege posturile afișate',
                    Icons.checklist_rounded,
                    '${filter.picked.length}',
                    onPressed: () => showTvStationPicker(context)),
            ]);
      },
    );
  }

  void _chooseStationFilterMode(BuildContext context, StationFilter filter) =>
      showTvChoiceSheet<StationFilterMode>(
        context,
        title: 'Posturi afișate',
        explanation: 'Ce posturi apar în aplicație. Alegerea rămâne pe '
            'acest televizor.',
        selected: filter.mode,
        choices: [
          for (final mode in StationFilterMode.values)
            TvChoice(mode, mode.label, mode.tvExplanation),
        ],
        onChoose: (mode) {
          AnalyticsService.instance.capture('button_clicked', {
            'button_name': 'station_filter_mode',
            'mode': mode.name,
            'platform': 'android_tv',
          });
          _data.setStationFilter(_data.stationFilter.value.copyWith(mode: mode));
        },
      );
}

String _stationsFooter(StationFilter filter) => switch (filter.mode) {
      StationFilterMode.all => 'Poți ascunde unele posturi sau poți păstra '
          'doar câteva. Postul care cântă nu se oprește.',
      StationFilterMode.hideSome => 'Posturile ascunse dispar din toate '
          'listele și de la Favorite. Rămân favorite și revin când le '
          'afișezi din nou.',
      StationFilterMode.onlySome when filter.only.isEmpty => 'Niciun post '
          'ales încă, așa că se văd toate. Alege posturile pe care vrei să '
          'le vezi.',
      StationFilterMode.onlySome => 'Se văd doar posturile alese, în toate '
          'listele. Celelalte rămân favorite, dacă erau, și revin când le '
          'afișezi din nou.',
    };

/// The TV says "post", as Apple TV, where the phone says "stație".
extension TvStationFilterModeWords on StationFilterMode {
  String get tvExplanation => switch (this) {
        StationFilterMode.all => 'Se văd toate posturile.',
        StationFilterMode.hideSome => 'Alegi posturile care nu se mai văd.',
        StationFilterMode.onlySome => 'Alegi singurele posturi care se văd.',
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
        return TvSettingsGroup('Ecran de redare', rows: [
          TvSettingsRow('Pornește după', Icons.auto_awesome_rounded,
              tvDelayLabel(ambient.screensaverDelay),
              autofocus: true,
              onPressed: () => _chooseDelay(
                    context,
                    'Ecran de redare',
                    'După cât timp fără să apeși vreun buton aplicația trece în '
                        'ecranul de redare: imaginea, melodia și ora.',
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
          TvSettingsRow('Versuri pe ecranul de redare', Icons.lyrics_outlined,
              ambient.showsRestingLyrics ? 'Pornit' : 'Oprit',
              onPressed: () => _chooseRestingLyrics(context)),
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
                        'buton ecranul de redare arată versetul zilei.',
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
    ? 'Între aceste ore ecranul de redare e mai întunecat și apar doar '
        'imagini de noapte.'
    : 'Pornește-le ca ecranul să se întunece seara și să apară doar '
        'imagini de noapte.';

void _chooseNightHours(BuildContext context) => showTvChoiceSheet<bool>(
      context,
      title: 'Orele de noapte',
      explanation: 'Între orele alese ecranul de redare e mai întunecat și '
          'apar doar imagini de noapte.',
      selected: TvNightModes.instance.hasNightHours,
      choices: const [TvChoice(true, 'Pornit'), TvChoice(false, 'Oprit')],
      onChoose: TvNightModes.instance.setHasNightHours,
    );

void _chooseRestingLyrics(BuildContext context) => showTvChoiceSheet<bool>(
      context,
      title: 'Versuri pe ecranul de redare',
      explanation: 'Când melodia are versuri, ecranul de redare le arată pe '
          'măsură ce se cântă. Oprit, ecranul arată doar că melodia are '
          'versuri; le poți deschide de pe pagina postului.',
      selected: TvAmbientSettings.instance.showsRestingLyrics,
      choices: const [TvChoice(true, 'Pornit'), TvChoice(false, 'Oprit')],
      onChoose: TvAmbientSettings.instance.setShowsRestingLyrics,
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
