import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:rxdart/rxdart.dart';

import '../main.dart' show getIt;
import '../services/analytics_service.dart';
import '../services/now_playing_sanitizer.dart';
import '../services/station_data_service.dart';
import '../services/station_filter.dart';
import '../theme.dart';
import '../tv/desktop/settings_panel.dart';
import '../tv/tv_platform.dart';
import '../types/Station.dart';
import '../utils/romanian_count.dart';
import '../widgets/pinned_title_sliver_header.dart';

/// Settings' "Stații afișate": which stations the app lists. "Toate" (the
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

  static const String title = 'Stații afișate';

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
        romanianCount(hidden.length, one: 'stație ascunsă', many: 'stații ascunse'),
      StationFilterMode.onlySome =>
        'Doar ${romanianCount(picked, one: 'stație', many: 'stații')}',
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
          child: _ModeCard(selected: _filter.mode, onChoose: _chooseMode),
        ),
        SliverToBoxAdapter(
          child: _Note(text: _note(context)),
        ),
        if (picking) ...[
          SliverToBoxAdapter(
            child: _PickerHeader(
              title: _filter.mode == StationFilterMode.hideSome
                  ? 'Stațiile care se văd'
                  : 'Alege stațiile afișate',
              onShowAll: _filter.picked.isEmpty ? null : _showAll,
              search: _SearchField(controller: _search),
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
                  return _StationSwitchRow(
                    key: ValueKey<String>(station.slug as String),
                    station: station,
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
          ? 'Nicio stație aleasă încă, așa că se văd toate. Pornește '
              'stațiile pe care vrei să le vezi.'
          : 'Toate stațiile sunt ascunse, așa că se văd toate.';
    }
    return switch (_filter.mode) {
      StationFilterMode.all => 'Poți ascunde unele stații sau poți păstra '
          'doar câteva. Stația care cântă nu se oprește.',
      _ => '${_whereLeftOut(context)} O stație favorită rămâne la Favorite '
          'și revine când o afișezi din nou.',
    };
  }
}

/// Where a station left out no longer shows. A computer has no car.
String _whereLeftOut(BuildContext context) {
  if (TvPlatform.isDesktop) {
    return 'Stațiile oprite nu apar în lista de stații, la Favorite și '
        'nici în căutare.';
  }
  final car = switch (Theme.of(context).platform) {
    TargetPlatform.iOS || TargetPlatform.macOS => 'CarPlay',
    _ => 'Android Auto',
  };
  return 'Stațiile oprite nu apar în lista de stații, la Favorite, în '
      'căutare, în widgeturi și nici în $car.';
}

/// The colors of the settings page's grouped cards, in the current theme.
class _Grouped {
  _Grouped.of(BuildContext context)
      : dark = Theme.of(context).brightness == Brightness.dark;

  final bool dark;

  Color get card => dark ? AppColors.groupedCardDark : AppColors.groupedCard;
  Color get text => dark ? AppColors.groupedTextDark : AppColors.groupedText;
  Color get secondary => dark
      ? AppColors.groupedTextSecondaryDark
      : AppColors.groupedTextSecondary;
  Color get divider =>
      dark ? AppColors.groupedDividerDark : AppColors.groupedDivider;
  Color get action =>
      dark ? AppColors.groupedAction : AppColors.groupedActionOnLight;
}

/// The three modes, the chosen one checked.
class _ModeCard extends StatelessWidget {
  const _ModeCard({required this.selected, required this.onChoose});

  final StationFilterMode selected;
  final ValueChanged<StationFilterMode> onChoose;

  @override
  Widget build(BuildContext context) {
    final colors = _Grouped.of(context);
    const modes = StationFilterMode.values;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
      child: Material(
        color: colors.card,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        clipBehavior: Clip.antiAlias,
        child: Column(
          children: [
            for (final (index, mode) in modes.indexed) ...[
              _ModeRow(
                mode: mode,
                isSelected: mode == selected,
                onTap: () => onChoose(mode),
              ),
              if (index < modes.length - 1)
                Divider(
                  height: 0.5,
                  thickness: 0.5,
                  indent: 16,
                  color: colors.divider,
                ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ModeRow extends StatelessWidget {
  const _ModeRow({
    required this.mode,
    required this.isSelected,
    required this.onTap,
  });

  final StationFilterMode mode;
  final bool isSelected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = _Grouped.of(context);
    return Semantics(
      selected: isSelected,
      inMutuallyExclusiveGroup: true,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(mode.label,
                        style: TextStyle(fontSize: 16, color: colors.text)),
                    const SizedBox(height: 2),
                    Text(mode.explanation,
                        style:
                            TextStyle(fontSize: 13, color: colors.secondary)),
                  ],
                ),
              ),
              AnimatedOpacity(
                opacity: isSelected ? 1 : 0,
                duration: const Duration(milliseconds: 150),
                child: Icon(Icons.check_rounded, color: colors.action),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A line of grey text under a card.
class _Note extends StatelessWidget {
  const _Note({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(32, 8, 32, 8),
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 250),
        child: Text(
          text,
          key: ValueKey(text),
          style: TextStyle(
            fontSize: 13,
            height: 1.4,
            color: _Grouped.of(context).secondary,
          ),
        ),
      ),
    );
  }
}

/// The list's title with "Arată toate", and the search field.
class _PickerHeader extends StatelessWidget {
  const _PickerHeader({
    required this.title,
    required this.onShowAll,
    required this.search,
  });

  final String title;

  /// Null while there is nothing to clear.
  final VoidCallback? onShowAll;
  final Widget search;

  @override
  Widget build(BuildContext context) {
    final colors = _Grouped.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(left: 16),
                  child: Text(
                    title.toUpperCase(),
                    style: TextStyle(
                      fontSize: 13,
                      letterSpacing: 0.3,
                      color: colors.secondary,
                    ),
                  ),
                ),
              ),
              TextButton(
                onPressed: onShowAll,
                style: TextButton.styleFrom(foregroundColor: colors.action),
                child: const Text('Arată toate'),
              ),
            ],
          ),
          search,
        ],
      ),
    );
  }
}

/// "Caută o stație", a field in the color of the list's card.
class _SearchField extends StatelessWidget {
  const _SearchField({required this.controller});

  final TextEditingController controller;

  @override
  Widget build(BuildContext context) {
    final colors = _Grouped.of(context);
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
        hintText: 'Caută o stație',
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
        'Nicio stație găsită.',
        textAlign: TextAlign.center,
        style: TextStyle(fontSize: 15, color: _Grouped.of(context).secondary),
      ),
    );
  }
}

/// A station: its logo and name, and a switch that shows it in the lists
/// or leaves it out. Rows join into one card, rounded at its ends.
class _StationSwitchRow extends StatelessWidget {
  const _StationSwitchRow({
    super.key,
    required this.station,
    required this.isOn,
    required this.isFirst,
    required this.isLast,
    required this.onChanged,
  });

  static const _thumbnailSize = 44.0;

  final Station station;
  final bool isOn;
  final bool isFirst;
  final bool isLast;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    final colors = _Grouped.of(context);
    const radius = Radius.circular(16);
    return Material(
      color: colors.card,
      borderRadius: BorderRadius.vertical(
        top: isFirst ? radius : Radius.zero,
        bottom: isLast ? radius : Radius.zero,
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          InkWell(
            onTap: () => onChanged(!isOn),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
              child: Row(
                children: [
                  AnimatedOpacity(
                    opacity: isOn ? 1 : 0.45,
                    duration: const Duration(milliseconds: 150),
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(10),
                      child: SizedBox.square(
                        dimension: _thumbnailSize,
                        child: station.logo,
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(
                      station.displayTitle,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 16,
                        color: isOn ? colors.text : colors.secondary,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Switch.adaptive(
                    value: isOn,
                    onChanged: onChanged,
                    activeTrackColor: colors.dark
                        ? const Color(0xff48a868)
                        : const Color(0xff34c759),
                  ),
                ],
              ),
            ),
          ),
          if (!isLast)
            Padding(
              padding: const EdgeInsets.only(left: 12 + _thumbnailSize + 12),
              child: Divider(
                height: 0.5,
                thickness: 0.5,
                color: colors.divider,
              ),
            ),
        ],
      ),
    );
  }
}
