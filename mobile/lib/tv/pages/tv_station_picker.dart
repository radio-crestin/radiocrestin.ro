import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import '../../services/analytics_service.dart';
import '../../services/now_playing_sanitizer.dart';
import '../../services/station_data_service.dart';
import '../../services/station_filter.dart';
import '../../types/Station.dart';
import '../../utils/romanian_count.dart';
import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_sheet.dart';

/// Settings' "Posturi afișate" value: "Toate", "3 ascunse", "Doar 5", as
/// Apple TV's (`StationFilter.summary`).
String tvStationFilterSummary(StationFilter filter, List<String> hidden) {
  if (hidden.isEmpty) return 'Toate';
  return switch (filter.mode) {
    StationFilterMode.all => 'Toate',
    StationFilterMode.hideSome =>
      romanianCount(hidden.length, one: 'ascuns', many: 'ascunse'),
    StationFilterMode.onlySome => 'Doar ${filter.only.length}',
  };
}

/// Opens the list of every station, to pick the ones "Ascunde unele" hides
/// or the only ones "Doar unele" shows, as Apple TV's `StationPickerSheet`:
/// a page of its own, the first station in focus. A long list, so no
/// "Gata": Back closes it.
Future<void> showTvStationPicker(BuildContext context) {
  return Navigator.of(context).push(PageRouteBuilder<void>(
    opaque: true,
    transitionDuration: const Duration(milliseconds: 200),
    pageBuilder: (context, _, __) => const _StationPicker(),
    transitionsBuilder: (context, animation, _, child) => SlideTransition(
      position: Tween(begin: const Offset(0, 0.05), end: Offset.zero)
          .animate(animation),
      child: child,
    ),
  ));
}

class _StationPicker extends StatefulWidget {
  const _StationPicker();

  @override
  State<_StationPicker> createState() => _StationPickerState();
}

class _StationPickerState extends State<_StationPicker> {
  final StationDataService _data = GetIt.instance<StationDataService>();
  StreamSubscription<StationFilter>? _subscription;
  late StationFilter _filter = _data.stationFilter.value;

  /// The catalog as it was when the page opened, by name: a metadata
  /// update does not move the rows under the focus.
  late final List<Station> _stations = [..._data.stations.value]..sort(
      (a, b) => NowPlayingSanitizer.normalize(a.displayTitle)
          .compareTo(NowPlayingSanitizer.normalize(b.displayTitle)));

  late final List<String> _catalog = [
    for (final s in _stations) s.slug as String,
  ];

  @override
  void initState() {
    super.initState();
    _subscription = _data.stationFilter.stream.listen((filter) {
      if (mounted) setState(() => _filter = filter);
    });
  }

  @override
  void dispose() {
    _subscription?.cancel();
    super.dispose();
  }

  void _toggle(Station station) {
    final slug = station.slug as String;
    _apply(_filter.withPicked(slug, !_filter.picked.contains(slug)));
  }

  void _showAll() {
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'station_filter_show_all',
      'mode': _filter.mode.name,
      'platform': 'android_tv',
    });
    _apply(_filter.cleared());
  }

  void _apply(StationFilter filter) {
    setState(() => _filter = filter);
    unawaited(_data.setStationFilter(filter));
  }

  @override
  Widget build(BuildContext context) {
    return Material(
      color: const Color(0xFF121214),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(48, 36, 48, 0),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(width: 280, child: _side()),
            const SizedBox(width: 40),
            Expanded(child: _list()),
          ],
        ),
      ),
    );
  }

  Widget _side() {
    final hiding = _filter.mode == StationFilterMode.hideSome;
    final showsAll = _filter.showsAllForLackOfChoice(_catalog);
    final shown = _stations.length -
        _filter.hiddenAmong(_catalog).where(_catalog.contains).length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        TvSheetHeading(
          title: hiding ? 'Posturi ascunse' : 'Posturi afișate',
          explanation: hiding
              ? 'Apasă pe un post ca să-l ascunzi din toate listele. Postul '
                  'care cântă acum nu se oprește.'
              : 'Apasă pe posturile pe care vrei să le vezi; celelalte '
                  'dispar din toate listele.',
        ),
        const SizedBox(height: 14),
        AnimatedSwitcher(
          duration: const Duration(milliseconds: 200),
          child: Text(
            showsAll
                ? 'Niciun post ales, așa că se văd toate.'
                : 'Se văd ${romanianCount(shown, one: 'post', many: 'posturi')}'
                    ' din ${_stations.length}.',
            key: ValueKey('$showsAll$shown'),
            style: TextStyle(
              color: showsAll ? TvColors.recommended : TvColors.textTertiary,
              fontSize: 12.5,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
        const SizedBox(height: 16),
        // Always there, so the focus never loses it under the remote.
        TvPillButton(
            label: 'Arată toate',
            icon: Icons.restart_alt_rounded,
            onPressed: _showAll,
          ),
        const SizedBox(height: 16),
        const Text('Apasă Înapoi ca să închizi.',
            style: TextStyle(color: TvColors.textTertiary, fontSize: 11)),
      ],
    );
  }

  Widget _list() {
    return ListView.builder(
      clipBehavior: Clip.none,
      padding: const EdgeInsets.only(bottom: 48),
      itemCount: _stations.length,
      itemBuilder: (context, index) {
        final station = _stations[index];
        return _StationRow(
          key: ValueKey<String>(station.slug as String),
          station: station,
          mode: _filter.mode,
          isPicked: _filter.picked.contains(station.slug),
          autofocus: index == 0,
          onSelect: () => _toggle(station),
        );
      },
    );
  }
}

/// A station of the picker: its logo and name, and on the right what the
/// mark means: an eye crossed out for a hidden one, a check for one of the
/// only ones shown.
class _StationRow extends StatelessWidget {
  const _StationRow({
    super.key,
    required this.station,
    required this.mode,
    required this.isPicked,
    required this.autofocus,
    required this.onSelect,
  });

  final Station station;
  final StationFilterMode mode;
  final bool isPicked;
  final bool autofocus;
  final VoidCallback onSelect;

  bool get _isHidden => mode == StationFilterMode.hideSome && isPicked;

  /// What a screen reader says of the mark.
  String get _state => mode == StationFilterMode.hideSome
      ? (isPicked ? 'ascuns' : 'afișat')
      : (isPicked ? 'ales' : 'neales');

  @override
  Widget build(BuildContext context) {
    final title = station.displayTitle;
    return TvFocusable(
      autofocus: autofocus,
      onSelect: onSelect,
      scrollIntoView: true,
      semanticLabel: '$title, $_state',
      builder: (context, focused, _) {
        final ink = focused ? const Color(0xFF1C1C1E) : Colors.white;
        return Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: AnimatedScale(
            scale: focused ? 1.02 : 1,
            duration: TvLook.focusChange,
            child: AnimatedContainer(
              duration: TvLook.focusChange,
              height: 48,
              padding: const EdgeInsets.symmetric(horizontal: 10),
              decoration: BoxDecoration(
                color: focused ? Colors.white : const Color(0x1AFFFFFF),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(
                children: [
                  Opacity(
                    opacity: _isHidden ? 0.4 : 1,
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(6),
                      child: SizedBox.square(
                          dimension: 34, child: station.logo),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                            color: ink.withValues(alpha: _isHidden ? 0.55 : 1),
                            fontSize: 14,
                            fontWeight: FontWeight.w500)),
                  ),
                  AnimatedOpacity(
                    opacity: isPicked ? 1 : 0,
                    duration: const Duration(milliseconds: 150),
                    child: Icon(
                      mode == StationFilterMode.hideSome
                          ? Icons.visibility_off_rounded
                          : Icons.check_rounded,
                      size: 18,
                      color: focused ? TvColors.primary : ink,
                    ),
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
