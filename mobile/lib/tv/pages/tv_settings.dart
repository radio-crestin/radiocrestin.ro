import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:get_it/get_it.dart';

import '../../appAudioHandler.dart';
import '../../globals.dart' as globals;
import '../../seek_mode_manager.dart';
import '../../services/analytics_service.dart';
import '../../services/default_settings.dart';
import '../../services/home_display.dart';
import '../../services/station_data_service.dart';
import '../ambient/tv_ambient_settings.dart';
import '../ambient/tv_fireplace.dart';
import '../widgets/tv_circle_button.dart';
import 'tv_settings_rows.dart';
import 'tv_settings_sections.dart';
import 'tv_settings_sheets.dart';
import 'tv_station_picker.dart';

/// Android TV's Settings, in Apple TV's style (`SettingsView.swift`): the
/// page's icon and "Setări" on the left; on the right, groups of filled
/// rows (icon, name, value, chevron), the first one in focus.
///
/// "Încărcare în avans" opens its choices at once; "Posturi afișate", "Mod
/// de noapte", "Ecran de redare", "Versetul zilei", "Șemineu" and "Legal"
/// open their section in a modal ([showTvSettingsSection]), whose choices stack over it. Left from
/// the rows reaches "Înapoi", Right from it comes back; "Înapoi" and Back
/// close the page.
class TvSettings extends StatefulWidget {
  const TvSettings({super.key, required this.onClose});

  final VoidCallback onClose;

  @override
  State<TvSettings> createState() => _TvSettingsState();
}

class _TvSettingsState extends State<TvSettings> {
  final _back = FocusNode(debugLabel: 'settings-back');

  /// Around the rows, whichever holds the focus among them.
  final _rows = FocusNode(debugLabel: 'settings-rows', canRequestFocus: false);

  /// The row Left left, which Right from "Înapoi" comes back to.
  FocusNode? _lastRow;

  @override
  void dispose() {
    _back.dispose();
    _rows.dispose();
    super.dispose();
  }

  KeyEventResult _rowsKey(FocusNode node, KeyEvent event) {
    if (event.logicalKey != LogicalKeyboardKey.arrowLeft) {
      return KeyEventResult.ignored;
    }
    if (event is KeyDownEvent) {
      _lastRow = FocusManager.instance.primaryFocus;
      _back.requestFocus();
    }
    return KeyEventResult.handled;
  }

  KeyEventResult _backArrow(TraversalDirection to) {
    if (to != TraversalDirection.right) return KeyEventResult.ignored;
    final last = _lastRow;
    final target = last != null && last.context != null
        ? last
        : _rows.descendants.where((n) => n.canRequestFocus).firstOrNull;
    target?.requestFocus();
    return KeyEventResult.handled;
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) widget.onClose();
      },
      // A route of its own: Material gives its words their style.
      child: Material(
        color: const Color(0xFF121214),
        child: Stack(
          children: [
            Row(
              children: [
                const SizedBox(width: 340, child: _PageMark()),
                Expanded(
                  child: Focus(
                    focusNode: _rows,
                    skipTraversal: true,
                    onKeyEvent: _rowsKey,
                    child: const _Groups(),
                  ),
                ),
              ],
            ),
            Positioned(
              top: 20,
              left: 24,
              child: TvBackButton(
                focusNode: _back,
                onArrow: _backArrow,
                onPressed: widget.onClose,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _PageMark extends StatelessWidget {
  const _PageMark();

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Container(
          width: 150,
          height: 150,
          decoration: BoxDecoration(
            gradient: const LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: [Color(0xFF737373), Color(0xFF404040)],
            ),
            borderRadius: BorderRadius.circular(32),
          ),
          child: const Icon(Icons.settings_rounded,
              size: 80, color: Color(0xE6FFFFFF)),
        ),
        const SizedBox(height: 16),
        const Text('Setări',
            style: TextStyle(
                color: Colors.white,
                fontSize: 24,
                fontWeight: FontWeight.w700)),
      ],
    );
  }
}

/// "Posturi afișate", with how many stations the choice leaves out.
class _StationFilterRow extends StatelessWidget {
  const _StationFilterRow({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final data = GetIt.instance<StationDataService>();
    return StreamBuilder<List<String>>(
      stream: data.hiddenStationSlugs.stream,
      initialData: data.hiddenStationSlugs.value,
      builder: (context, snapshot) => TvSettingsRow(
        'Posturi afișate',
        Icons.grid_view_rounded,
        tvStationFilterSummary(
            data.stationFilter.value, snapshot.data ?? const []),
        onPressed: onPressed,
      ),
    );
  }
}

/// "Aranjare", whose choices open at once, and "Categorii", whose section
/// opens.
class _HomeDisplayRows extends StatelessWidget {
  const _HomeDisplayRows({required this.onCategories});

  final VoidCallback onCategories;

  @override
  Widget build(BuildContext context) {
    final data = GetIt.instance<StationDataService>();
    return StreamBuilder<HomeDisplay>(
      stream: data.homeDisplay.stream,
      initialData: data.homeDisplay.value,
      builder: (context, snapshot) {
        final display = snapshot.data ?? const HomeDisplay();
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TvSettingsRow('Aranjare', Icons.grid_on_rounded,
                display.layout.tvLabel,
                onPressed: () => _chooseLayout(context, data, display)),
            TvSettingsRow('Categorii', Icons.view_agenda_outlined,
                display.categoriesSummary,
                onPressed: onCategories),
          ],
        );
      },
    );
  }

  void _chooseLayout(
    BuildContext context,
    StationDataService data,
    HomeDisplay display,
  ) =>
      showTvChoiceSheet<HomeLayout>(
        context,
        title: 'Aranjare',
        explanation: 'Cum stau posturile pe ecranul principal.',
        selected: display.layout,
        choices: [
          for (final layout in HomeLayout.values)
            TvChoice(layout, layout.tvLabel, layout.tvExplanation),
        ],
        onChoose: (layout) {
          AnalyticsService.instance.capture('button_clicked', {
            'button_name': 'home_layout',
            'layout': layout.name,
            'platform': 'android_tv',
          });
          data.setHomeDisplay(data.homeDisplay.value.copyWith(layout: layout));
        },
      );
}

/// The page's groups, as Apple TV's: "Redare", "Afișare", "Ajutor" and
/// "Despre aplicație".
class _Groups extends StatelessWidget {
  const _Groups();

  static const _whatsappNumber = '40766338046';

  /// The phone's WhatsApp link, with the app and the device named.
  static String get _whatsappUrl {
    final info =
        '[RadioCrestin/Android TV/v${globals.appVersion}/${globals.deviceId}]';
    final message = '$info\n\nBună ziua,\n';
    return 'https://wa.me/$_whatsappNumber?text=${Uri.encodeComponent(message)}';
  }

  /// Any change to what the rows show. The rows listen here, in their own
  /// build: a builder above a const widget would hand it back unchanged.
  static final _changes = Listenable.merge([
    TvAmbientSettings.instance,
    TvNightModes.instance,
    TvFireplaceSettings.instance,
    TvFireplace.instance,
    SeekModeManager.seekMode,
  ]);

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _changes,
      builder: (context, _) => _rows(context),
    );
  }

  ListView _rows(BuildContext context) {
    final ambient = TvAmbientSettings.instance;
    final night = TvNightModes.instance;
    final seek = SeekModeManager.seekMode.value;
    void open(TvSettingsSection section) =>
        showTvSettingsSection(context, section);
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 30, 40, 60),
      clipBehavior: Clip.none,
      children: [
        TvSettingsGroup('Redare', rows: [
          TvSettingsRow(
              'Încărcare în avans', Icons.history_rounded, _seekLabel(seek),
              autofocus: true, onPressed: () => _chooseSeekMode(context)),
        ]),
        TvSettingsGroup('Afișare', rows: [
          _StationFilterRow(
              onPressed: () => open(TvSettingsSection.stations)),
          _HomeDisplayRows(
              onCategories: () => open(TvSettingsSection.categories)),
          TvSettingsRow('Mod de noapte', Icons.nights_stay_rounded,
              tvNightHoursLabel(night),
              onPressed: () => open(TvSettingsSection.night)),
          TvSettingsRow('Ecran de redare', Icons.auto_awesome_rounded,
              tvDelayLabel(ambient.screensaverDelay),
              onPressed: () => open(TvSettingsSection.screensaver)),
          TvSettingsRow('Versetul zilei', Icons.menu_book_rounded,
              tvDelayLabel(ambient.verseDelay),
              onPressed: () => open(TvSettingsSection.verse)),
          TvSettingsRow('Șemineu', Icons.local_fire_department_outlined,
              tvFireplaceLabel(TvFireplaceSettings.instance),
              onPressed: () => open(TvSettingsSection.fireplace)),
        ]),
        TvSettingsGroup('Ajutor', rows: [
          TvSettingsRow('Scrie-ne pe WhatsApp', Icons.chat_rounded, 'Cod QR',
              onPressed: () => _openContact(context)),
          TvSettingsRow('Legal', Icons.description_outlined, '',
              onPressed: () => open(TvSettingsSection.legal)),
        ]),
        TvSettingsGroup('Despre aplicație', rows: [
          TvSettingsRow('Versiune', Icons.info_outline_rounded,
              '${globals.appVersion} (${globals.buildNumber})',
              showsChevron: false, onPressed: () {}),
          TvSettingsRow('Valori implicite', Icons.restart_alt_rounded, '',
              onPressed: () => _resetToDefaults(context)),
        ]),
      ],
    );
  }

  static String _seekLabel(SeekMode mode) => switch (mode) {
        SeekMode.instant => 'Live',
        SeekMode.twoMinutes => '2 minute',
        SeekMode.fiveMinutes => '5 minute',
      };

  void _chooseSeekMode(BuildContext context) => showTvChoiceSheet<SeekMode>(
        context,
        title: 'Încărcare în avans',
        explanation:
            'Cât de departe în urma transmisiunii live se ascultă radioul.',
        selected: SeekModeManager.seekMode.value,
        choices: const [
          TvChoice(SeekMode.instant, 'Live',
              'Asculți live, cu un mic decalaj de câteva secunde.'),
          TvChoice(
              SeekMode.twoMinutes,
              '2 minute',
              'Decalaj de 2 minute față de live. O cădere a internetului '
                  'mai scurtă de atât nu se aude.'),
          TvChoice(
              SeekMode.fiveMinutes,
              '5 minute',
              'Decalaj de 5 minute față de live. Pentru o conexiune '
                  'instabilă.'),
        ],
        onChoose: _setSeekMode,
      );

  /// As the phone's Settings: saved, applied to the playing station, and
  /// its song shown again for the new delay.
  static Future<void> _setSeekMode(SeekMode mode) async {
    if (mode == SeekModeManager.seekMode.value) return;
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'buffer_size',
      'seek_mode': mode.name,
      'platform': 'android_tv',
    });
    await SeekModeManager.saveSeekMode(mode);
    SeekModeManager.changeSeekMode(mode);
    await DefaultSettings.markUserSet(AppDefaultSettings.seekMode);
    final audio = GetIt.instance<AppAudioHandler>();
    await audio.reapplySeekOffset();
    audio.refreshCurrentMetadata();
  }

  void _openContact(BuildContext context) {
    AnalyticsService.instance
        .capture('whatsapp_contact', {'platform': 'android_tv'});
    showTvQrSheet(
      context,
      title: 'Scrie-ne pe WhatsApp',
      url: _whatsappUrl,
      caption: 'Scanează codul QR cu telefonul pentru a ne scrie direct pe '
          'WhatsApp. Mesajul include versiunea aplicației și ID-ul dispozitivului.',
      detail: '+40 766 338 046',
    );
  }

  Future<void> _resetToDefaults(BuildContext context) async {
    final ok = await showTvConfirm(
      context,
      title: 'Revii la valorile implicite?',
      message: 'Setările ecranului de redare, ale versetului, de noapte și '
          'șemineul. Favoritele, posturile afișate, aranjarea și categoriile '
          'rămân.',
      confirm: 'Revino',
    );
    if (ok) await TvSettingsDefaults.reset();
  }
}
