import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:rxdart/rxdart.dart';

import '../main.dart' show getIt;
import '../services/analytics_service.dart';
import '../services/now_playing_sanitizer.dart';
import '../services/station_data_service.dart';
import '../services/station_filter.dart';
import '../tv/desktop/settings_panel.dart';
import '../tv/tv_platform.dart';
import '../types/Station.dart';
import '../utils/romanian_count.dart';
import '../widgets/grouped_settings.dart';
import '../widgets/pinned_title_sliver_header.dart';

/// Settings' "Posturi afișate": which stations the app lists. "Toate" (the
/// default), "Ascunde unele" or "Doar unele", and under the last two every
/// station with its logo and a switch that shows or hides it, a search
/// field and "Arată toate", which shows them all again.
///
/// A station left out disappears from every list, the favorites, the
/// search, CarPlay, Android Auto and the home screen widgets; a favorite
/// stays one and comes back when shown again.
///
/// On desktop it is a page of the Settings panel, under its title bar
/// (back and close), at most [desktopMaxWidth] wide.
class StationFilterPage extends StatefulWidget {
  const StationFilterPage({super.key});

  static const String title = 'Posturi afișate';

  /// Pushes the page onto the navigation stack.
  static void show(BuildContext context) {
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        // Named so PostHog records a `$screen` for it.
        settings: const RouteSettings(name: '/station-filter'),
        builder: (_) => const StationFilterPage(),
      ),
    );
  }

  /// The widest the list gets on desktop, the Settings panel's width.
  static const double desktopMaxWidth = DesktopSettingsPanel.maxWidth;

  /// The settings row's value: "Toate", "3 stații ascunse", "Doar 5
  /// stații".
  static String summary(StationFilter filter, List<String> hidden) {
    final picked = filter.picked.length;
    return switch (filter.mode) {
      _ when hidden.isEmpty => 'Toate',
      StationFilterMode.all => 'Toate',
      StationFilterMode.hideSome =>
        romanianCount(hidden.length, one: 'post ascuns', many: 'posturi ascunse'),
      StationFilterMode.onlySome =>
        'Doar ${romanianCount(picked, one: 'post', many: 'posturi')}',
    };
  }

  @override
  State<StationFilterPage> createState() => _StationFilterPageState();
}

class _StationFilterPageState extends State<StationFilterPage> {
  final StationDataService _data = getIt<StationDataService>();
  final TextEditingController _search = TextEditingController();
  StreamSubscription<void>? _subscription;

  late StationFilter _filter = _data.stationFilter.value;

  /// Every station of the catalog, hidden ones too, by name.
  late List<Station> _stations = _byName(_data.stations.value);

  @override
  void initState() {
    super.initState();
    _search.addListener(_onSearchChanged);
    // The catalog's set of stations, not its every poll.
    _subscription = Rx.combineLatest2(
      _data.stationFilter.stream,
      _data.stations.stream
          .map((all) => [for (final s in all) s.slug as String])
          .distinct(_sameSlugs),
      (filter, _) => filter,
    ).listen((filter) {
      if (!mounted) return;
      setState(() {
        _filter = filter;
        _stations = _byName(_data.stations.value);
      });
    });
  }

  static bool _sameSlugs(List<String> a, List<String> b) =>
      a.length == b.length && a.toSet().containsAll(b);

  static List<Station> _byName(List<Station> stations) => [...stations]
    ..sort((a, b) => NowPlayingSanitizer.normalize(a.displayTitle)
        .compareTo(NowPlayingSanitizer.normalize(b.displayTitle)));

  @override
  void dispose() {
    _subscription?.cancel();
    _search.dispose();
    super.dispose();
  }

  void _onSearchChanged() => setState(() {});

  /// The stations whose name holds the search, with or without
  /// diacritics, as the station search finds them.
  List<Station> get _matching {
    final query = NowPlayingSanitizer.normalize(_search.text);
    if (query.isEmpty) return _stations;
    return [
      for (final station in _stations)
        if (NowPlayingSanitizer.normalize(station.displayTitle)
            .contains(query))
          station,
    ];
  }

  void _apply(StationFilter filter) {
    setState(() => _filter = filter);
    unawaited(_data.setStationFilter(filter));
  }

  void _chooseMode(StationFilterMode mode) {
    if (mode == _filter.mode) return;
    HapticFeedback.selectionClick();
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'station_filter_mode',
      'mode': mode.name,
    });
    _apply(_filter.copyWith(mode: mode));
  }

  /// Whether [station] shows with the current choice, before "nothing
  /// chosen shows them all": what its switch says.
  bool _isOn(Station station) => switch (_filter.mode) {
        StationFilterMode.all => true,
        StationFilterMode.hideSome => !_filter.hidden.contains(station.slug),
        StationFilterMode.onlySome => _filter.only.contains(station.slug),
      };

  void _setShown(Station station, bool shown) {
    HapticFeedback.lightImpact();
    final picked = _filter.mode == StationFilterMode.hideSome ? !shown : shown;
    _apply(_filter.withPicked(station.slug, picked));
  }

  void _showAll() {
    HapticFeedback.lightImpact();
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'station_filter_show_all',
      'mode': _filter.mode.name,
    });
    _apply(_filter.cleared());
  }

  @override
  Widget build(BuildContext context) {
    final isDesktop = TvPlatform.isDesktop;
    final picking = _filter.mode != StationFilterMode.all;
    final matching = picking ? _matching : const <Station>[];
    final page = CustomScrollView(
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      slivers: [
        if (!isDesktop)
          const PinnedTitleSliverHeader(title: StationFilterPage.title),
        SliverToBoxAdapter(
          child: GroupedChoiceCard<StationFilterMode>(
            choices: [
              for (final mode in StationFilterMode.values)
                (value: mode, label: mode.label, detail: mode.explanation),
            ],
            selected: _filter.mode,
            onChoose: _chooseMode,
          ),
        ),
        SliverToBoxAdapter(
          child: GroupedNote(text: _note(context)),
        ),
        if (picking) ...[
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  GroupedListHeader(
                    title: _filter.mode == StationFilterMode.hideSome
                        ? 'Posturile care se văd'
                        : 'Alege posturile afișate',
                    onShowAll: _filter.picked.isEmpty ? null : _showAll,
                  ),
                  _SearchField(controller: _search),
                ],
              ),
            ),
          ),
          if (matching.isEmpty)
            const SliverToBoxAdapter(child: _NoMatch())
          else
            SliverPadding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              sliver: SliverList.builder(
                itemCount: matching.length,
                itemBuilder: (context, index) {
                  final station = matching[index];
                  return GroupedSwitchRow(
                    key: ValueKey<String>(station.slug as String),
                    title: station.displayTitle,
                    leading: ClipRRect(
                      borderRadius: BorderRadius.circular(10),
                      child: SizedBox.square(dimension: 44, child: station.logo),
                    ),
                    isOn: _isOn(station),
                    isFirst: index == 0,
                    isLast: index == matching.length - 1,
                    onChanged: (shown) => _setShown(station, shown),
                  );
                },
              ),
            ),
        ],
        const SliverSafeArea(
          top: false,
          sliver: SliverToBoxAdapter(child: SizedBox(height: 40)),
        ),
      ],
    );
    if (!isDesktop) return Scaffold(body: page);
    return Scaffold(
      body: DesktopSettingsFrame(
        title: StationFilterPage.title,
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(
              maxWidth: StationFilterPage.desktopMaxWidth,
            ),
            child: page,
          ),
        ),
      ),
    );
  }

  /// What the choice does, under the modes. An empty "Doar unele" says
  /// that every station shows meanwhile.
  String _note(BuildContext context) {
    final catalog = [for (final s in _stations) s.slug as String];
    if (_filter.showsAllForLackOfChoice(catalog)) {
      return _filter.mode == StationFilterMode.onlySome
          ? 'Niciun post ales încă, așa că se văd toate. Pornește '
              'posturile pe care vrei să le vezi.'
          : 'Toate posturile sunt ascunse, așa că se văd toate.';
    }
    return switch (_filter.mode) {
      StationFilterMode.all => 'Poți ascunde unele posturi sau poți păstra '
          'doar câteva. Postul care se aude nu se oprește.',
      _ => '${_whereLeftOut(context)} Un post favorit rămâne la Favorite '
          'și revine când îl afișezi din nou.',
    };
  }
}

/// Where a station left out no longer shows. A computer has no car.
String _whereLeftOut(BuildContext context) {
  if (TvPlatform.isDesktop) {
    return 'Posturile oprite nu apar în lista de posturi, la Favorite și '
        'nici în căutare.';
  }
  final car = switch (Theme.of(context).platform) {
    TargetPlatform.iOS || TargetPlatform.macOS => 'CarPlay',
    _ => 'Android Auto',
  };
  return 'Posturile oprite nu apar în lista de posturi, la Favorite, în '
      'căutare, în widgeturi și nici în $car.';
}

/// "Caută o stație", a field in the color of the list's card.
class _SearchField extends StatelessWidget {
  const _SearchField({required this.controller});

  final TextEditingController controller;

  @override
  Widget build(BuildContext context) {
    final colors = GroupedColors.of(context);
    final border = OutlineInputBorder(
      borderRadius: BorderRadius.circular(12),
      borderSide: BorderSide.none,
    );
    return TextField(
      controller: controller,
      textInputAction: TextInputAction.search,
      autocorrect: false,
      cursorColor: colors.action,
      style: TextStyle(fontSize: 16, color: colors.text),
      decoration: InputDecoration(
        filled: true,
        fillColor: colors.card,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(vertical: 11),
        hintText: 'Caută un post',
        hintStyle: TextStyle(fontSize: 16, color: colors.secondary),
        prefixIcon:
            Icon(Icons.search_rounded, size: 20, color: colors.secondary),
        suffixIcon: controller.text.isEmpty
            ? null
            : IconButton(
                onPressed: controller.clear,
                tooltip: 'Șterge căutarea',
                icon: Icon(
                  Icons.cancel_rounded,
                  size: 18,
                  color: colors.secondary,
                ),
              ),
        border: border,
        enabledBorder: border,
        focusedBorder: border,
      ),
    );
  }
}

/// The search finds no station.
class _NoMatch extends StatelessWidget {
  const _NoMatch();

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(32, 24, 32, 0),
      child: Text(
        'Nu am găsit niciun post.',
        textAlign: TextAlign.center,
        style: TextStyle(fontSize: 15, color: GroupedColors.of(context).secondary),
      ),
    );
  }
}

