import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:get_it/get_it.dart';

import '../../appAudioHandler.dart';
import '../../globals.dart' as globals;
import '../../seek_mode_manager.dart';
import '../../services/analytics_service.dart';
import '../../services/default_settings.dart';
import '../ambient/tv_ambient_settings.dart';
import '../tv_theme.dart';
import '../widgets/tv_circle_button.dart';
import '../widgets/tv_focusable.dart';
import 'tv_settings_sheets.dart';

/// Android TV's Settings, in Apple TV's style (`SettingsView.swift`): the
/// page's icon and "Setări" on the left; on the right, grouped sections of
/// filled rows (icon, name, value, chevron), the first one in focus. A
/// press opens the setting's choices on their own ([showTvChoiceSheet]).
/// "Înapoi", Back and Left from the rows close it.
class TvSettings extends StatelessWidget {
  const TvSettings({super.key, required this.onClose});

  final VoidCallback onClose;

  static const _whatsappNumber = '40766338046';

  /// The phone's WhatsApp link, with the app and the device named.
  static String get _whatsappUrl {
    final info =
        '[RadioCrestin/Android TV/v${globals.appVersion}/${globals.deviceId}]';
    final message = '$info\n\nBuna ziua,\n';
    return 'https://wa.me/$_whatsappNumber?text=${Uri.encodeComponent(message)}';
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) onClose();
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
                  child: _LeftGoesBack(
                    onBack: onClose,
                    child: ListenableBuilder(
                      listenable: Listenable.merge([
                        TvAmbientSettings.instance,
                        TvNightModes.instance,
                        SeekModeManager.seekMode,
                      ]),
                      builder: (context, _) => const _Groups(),
                    ),
                  ),
                ),
              ],
            ),
            Positioned(
              top: 20,
              left: 24,
              child: TvBackButton(onPressed: onClose),
            ),
          ],
        ),
      ),
    );
  }
}

/// Left from the rows goes back, as on Apple TV's own pages: nothing
/// stands to their left but the page's icon.
class _LeftGoesBack extends StatelessWidget {
  const _LeftGoesBack({required this.onBack, required this.child});

  final VoidCallback onBack;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Focus(
      canRequestFocus: false,
      skipTraversal: true,
      onKeyEvent: (node, event) {
        if (event.logicalKey != LogicalKeyboardKey.arrowLeft) {
          return KeyEventResult.ignored;
        }
        if (event is KeyDownEvent) onBack();
        return KeyEventResult.handled;
      },
      child: child,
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

class _Groups extends StatelessWidget {
  const _Groups();

  @override
  Widget build(BuildContext context) {
    final ambient = TvAmbientSettings.instance;
    final night = TvNightModes.instance;
    final seek = SeekModeManager.seekMode.value;
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 30, 40, 60),
      clipBehavior: Clip.none,
      children: [
        _Group('Redare', rows: [
          _Row('Încărcare în avans', Icons.history_rounded, _seekLabel(seek),
              autofocus: true, onPressed: () => _chooseSeekMode(context)),
        ]),
        _Group('Mod de noapte', footer: _nightFooter(night), rows: [
          _Row('Orele de noapte', Icons.nights_stay_rounded,
              _nightHours(night),
              onPressed: () => _chooseNightHours(context)),
          if (night.hasNightHours) ...[
            _Row('Începe la', Icons.wb_twilight_rounded,
                tvHourLabel(night.nightStart),
                onPressed: () => _chooseHour(context, start: true)),
            _Row('Se termină la', Icons.wb_sunny_outlined,
                tvHourLabel(night.nightEnd),
                onPressed: () => _chooseHour(context, start: false)),
            _Row('Întunecare', Icons.contrast_rounded, _dimLabel(night.nightDim),
                onPressed: () => _chooseDim(context)),
          ],
        ]),
        _Group('Ecran de repaus', rows: [
          _Row('În player', Icons.smart_display_outlined,
              tvDelayLabel(ambient.playerIdleDelay),
              onPressed: () => _chooseDelay(
                    context,
                    'În player',
                    'După cât timp fără să apeși vreun buton un video își '
                        'ascunde butoanele.',
                    TvAmbientSettings.playerIdleChoices,
                    ambient.playerIdleDelay,
                    ambient.setPlayerIdleDelay,
                  )),
          _Row('Pe ecranul principal', Icons.auto_awesome_rounded,
              tvDelayLabel(ambient.screensaverDelay),
              onPressed: () => _chooseDelay(
                    context,
                    'Pe ecranul principal',
                    'După cât timp fără să apeși vreun buton ecranul trece '
                        'în ecranul de repaus: imaginea, melodia și ora.',
                    TvAmbientSettings.screensaverChoices,
                    ambient.screensaverDelay,
                    ambient.setScreensaverDelay,
                  )),
          _Row('Schimbă imaginea de fundal', Icons.photo_library_outlined,
              tvDelayLabel(ambient.pictureInterval),
              onPressed: () => _chooseDelay(
                    context,
                    'Schimbă imaginea de fundal',
                    'La ce interval apare treptat o altă imagine.',
                    TvAmbientSettings.pictureChoices,
                    ambient.pictureInterval,
                    ambient.setPictureInterval,
                  )),
        ]),
        _Group('Versetul zilei', rows: [
          _Row('Arată versetul', Icons.menu_book_rounded,
              tvDelayLabel(ambient.verseDelay),
              onPressed: () => _chooseDelay(
                    context,
                    'Arată versetul',
                    'Cât nu se ascultă nimic, după cât timp fără să apeși '
                        'vreun buton ecranul de repaus arată versetul zilei.',
                    TvAmbientSettings.verseChoices,
                    ambient.verseDelay,
                    ambient.setVerseDelay,
                  )),
          _Row('Fundal', Icons.image_outlined, ambient.verseBackground.label,
              onPressed: () => _chooseVerseBackground(context)),
        ]),
        _Group('Contact', rows: [
          _Row('Scrie-ne pe WhatsApp', Icons.chat_rounded, 'Cod QR',
              onPressed: () => _openContact(context)),
        ]),
        _Group('Legal', rows: [
          _Row('Termeni și condiții', Icons.description_outlined, '',
              onPressed: () => showTvLegalText(context,
                  title: 'Termeni și condiții',
                  url: 'https://www.radiocrestin.ro/terms-of-service/')),
          _Row('Politica de confidențialitate', Icons.shield_outlined, '',
              onPressed: () => showTvLegalText(context,
                  title: 'Politica de confidențialitate',
                  url: 'https://www.radiocrestin.ro/privacy-policy/')),
          _Row('Site web', Icons.public_rounded, 'radiocrestin.ro',
              onPressed: () => showTvQrSheet(context,
                  title: 'Site web',
                  url: 'https://www.radiocrestin.ro',
                  caption: 'Scanează codul cu telefonul pentru a deschide '
                      'linkul')),
        ]),
        _Group('Despre aplicație', rows: [
          _Row('Versiune', Icons.info_outline_rounded,
              '${globals.appVersion} (${globals.buildNumber})',
              showsChevron: false, onPressed: () {}),
          _Row('Valori implicite', Icons.restart_alt_rounded, '',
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

  static String _nightHours(TvNightModes night) => night.hasNightHours
      ? '${tvHourLabel(night.nightStart)} – ${tvHourLabel(night.nightEnd)}'
      : 'Oprit';

  static String _nightFooter(TvNightModes night) => night.hasNightHours
      ? 'Între aceste ore ecranul de repaus e mai întunecat și apar doar '
          'imagini de noapte.'
      : 'Pornește-le ca ecranul să se întunece seara și să apară doar '
          'imagini de noapte.';

  static String _dimLabel(double level) => level < 0.3
      ? 'Ușoară'
      : level < 0.45
          ? 'Medie'
          : level < 0.6
              ? 'Puternică'
              : 'Foarte puternică';

  void _chooseSeekMode(BuildContext context) => showTvChoiceSheet<SeekMode>(
        context,
        title: 'Încărcare în avans',
        explanation:
            'Cât de departe în urma transmisiunii live se ascultă radioul.',
        selected: SeekModeManager.seekMode.value,
        choices: const [
          TvChoice(SeekMode.instant, 'Live',
              'Asculți live, cu un mic decalaj de câteva secunde.'),
          TvChoice(SeekMode.twoMinutes, '2 minute',
              'Decalaj de 2 minute față de live. O cădere a internetului '
                  'mai scurtă de atât nu se aude.'),
          TvChoice(SeekMode.fiveMinutes, '5 minute',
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
            TvChoice(level, _dimLabel(level)),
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

  void _openContact(BuildContext context) {
    AnalyticsService.instance
        .capture('whatsapp_contact', {'platform': 'android_tv'});
    showTvQrSheet(
      context,
      title: 'Scrie-ne pe WhatsApp',
      url: TvSettings._whatsappUrl,
      caption: 'Scanează codul QR cu telefonul pentru a ne scrie direct pe '
          'WhatsApp. Mesajul include automat versiunea aplicației.',
      detail: '+40 766 338 046',
    );
  }

  Future<void> _resetToDefaults(BuildContext context) async {
    final ok = await showTvConfirm(
      context,
      title: 'Revii la valorile implicite?',
      message: 'Setările de repaus, ale versetului și de noapte. Favoritele '
          'rămân.',
      confirm: 'Revino',
    );
    if (ok) await TvSettingsDefaults.reset();
  }
}

class _Group extends StatelessWidget {
  const _Group(this.title, {required this.rows, this.footer});

  final String title;
  final List<Widget> rows;
  final String? footer;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 22),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(left: 10, bottom: 6),
            child: Text(title,
                style: const TextStyle(
                    color: TvColors.textSecondary,
                    fontSize: 13,
                    fontWeight: FontWeight.w600)),
          ),
          ...rows,
          if (footer != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 2, 10, 0),
              child: Text(footer!,
                  style: const TextStyle(
                      color: TvColors.textTertiary, fontSize: 10.5)),
            ),
        ],
      ),
    );
  }
}

class _Row extends StatelessWidget {
  const _Row(
    this.title,
    this.icon,
    this.value, {
    required this.onPressed,
    this.autofocus = false,
    this.showsChevron = true,
  });

  final String title;
  final IconData icon;
  final String value;
  final VoidCallback onPressed;
  final bool autofocus;
  final bool showsChevron;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      autofocus: autofocus,
      onSelect: onPressed,
      scrollIntoView: true,
      semanticLabel: '$title, $value',
      builder: (context, focused, _) {
        final ink = focused ? const Color(0xFF1C1C1E) : Colors.white;
        final faint = ink.withValues(alpha: 0.6);
        return Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: AnimatedScale(
            scale: focused ? 1.02 : 1,
            duration: TvLook.focusChange,
            child: AnimatedContainer(
              duration: TvLook.focusChange,
              height: 40,
              padding: const EdgeInsets.symmetric(horizontal: 12),
              decoration: BoxDecoration(
                color: focused ? Colors.white : const Color(0x1AFFFFFF),
                borderRadius: BorderRadius.circular(8),
                boxShadow: focused
                    ? const [
                        BoxShadow(
                            color: Color(0x66000000),
                            blurRadius: 12,
                            offset: Offset(0, 5)),
                      ]
                    : null,
              ),
              child: Row(
                children: [
                  SizedBox(
                      width: 26, child: Icon(icon, size: 17, color: ink)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                            color: ink,
                            fontSize: 14,
                            fontWeight: FontWeight.w500)),
                  ),
                  Text(value, style: TextStyle(color: faint, fontSize: 13)),
                  const SizedBox(width: 6),
                  Opacity(
                    opacity: showsChevron ? 1 : 0,
                    child: Icon(Icons.chevron_right_rounded,
                        size: 18, color: faint),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}
