import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../main.dart' show getIt;
import '../queries/getStations.graphql.dart';
import '../services/analytics_service.dart';
import '../services/home_display.dart';
import '../services/station_data_service.dart';
import '../tv/desktop/settings_panel.dart';
import '../tv/tv_platform.dart';
import '../utils/romanian_count.dart';
import '../widgets/grouped_settings.dart';
import '../widgets/pinned_title_sliver_header.dart';

/// Settings' "Categorii": which of the home page's lists show. On the
/// phone "Favorite" is the section over the stations, "Pentru tine" the
/// list of every station, and the other categories those of its filter:
///
/// - "Toate": as always;
/// - "Doar Pentru tine": the list of every station, without the Favorite
///   section and without the category filter;
/// - "Doar Favorite": the Favorite section alone, or a line saying how to
///   add one;
/// - "Ascunde unele": a switch for "Favorite" and for each category; the
///   hidden ones leave the page and its filter.
class HomeCategoriesPage extends StatefulWidget {
  const HomeCategoriesPage({super.key});

  static const String title = 'Categorii';

  static void show(BuildContext context) {
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        settings: const RouteSettings(name: '/home-categories'),
        builder: (_) => const HomeCategoriesPage(),
      ),
    );
  }

  @override
  State<HomeCategoriesPage> createState() => _HomeCategoriesPageState();
}

/// A category the phone can hide: its key, name and stations on show.
typedef _Category = ({String key, String title, int stationCount});

class _HomeCategoriesPageState extends State<HomeCategoriesPage> {
  final StationDataService _data = getIt<StationDataService>();
  StreamSubscription<HomeDisplay>? _subscription;
  late HomeDisplay _display = _data.homeDisplay.value;
  late final List<_Category> _categories = _phoneCategories();

  @override
  void initState() {
    super.initState();
    _subscription = _data.homeDisplay.stream.listen((display) {
      if (mounted) setState(() => _display = display);
    });
  }

  @override
  void dispose() {
    _subscription?.cancel();
    super.dispose();
  }

  /// "Favorite", then the categories of the filter, in its order, that
  /// hold stations on show.
  List<_Category> _phoneCategories() {
    final visible = {for (final s in _data.visibleStations) s.id as int};
    final groups = [..._data.stationGroups.value]
      ..sort((a, b) => a.order.compareTo(b.order));
    int countIn(Query$GetStations$station_groups group) => group
        .station_to_station_groups
        .where((link) => visible.contains(link.station_id))
        .length;
    return [
      (
        key: HomeDisplay.favoritesKey,
        title: 'Favorite',
        stationCount: _data.favoritesIn(_data.visibleStations).length,
      ),
      for (final group in groups)
        if (countIn(group) > 0)
          (
            key: HomeDisplay.groupKey(group.slug),
            title: group.name,
            stationCount: countIn(group),
          ),
    ];
  }

  void _apply(HomeDisplay display) {
    setState(() => _display = display);
    unawaited(_data.setHomeDisplay(display));
  }

  void _choose(HomeCategories categories) {
    if (categories == _display.categories) return;
    HapticFeedback.selectionClick();
    AnalyticsService.instance.capture('button_clicked', {
      'button_name': 'home_categories',
      'categories': categories.name,
    });
    _apply(_display.copyWith(categories: categories));
  }

  @override
  Widget build(BuildContext context) {
    final isDesktop = TvPlatform.isDesktop;
    final picking = _display.categories == HomeCategories.hideSome;
    final page = CustomScrollView(
      slivers: [
        if (!isDesktop)
          const PinnedTitleSliverHeader(title: HomeCategoriesPage.title),
        SliverToBoxAdapter(
          child: GroupedChoiceCard<HomeCategories>(
            choices: [
              for (final c in HomeCategories.values)
                (value: c, label: c.label, detail: c.explanation),
            ],
            selected: _display.categories,
            onChoose: _choose,
          ),
        ),
        SliverToBoxAdapter(child: GroupedNote(text: _note)),
        if (picking) ...[
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
              child: GroupedListHeader(
                title: 'Categoriile care se văd',
                onShowAll: _display.hiddenCategories.isEmpty
                    ? null
                    : () => _apply(
                        _display.copyWith(hiddenCategories: const {})),
              ),
            ),
          ),
          SliverPadding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            sliver: SliverList.builder(
              itemCount: _categories.length,
              itemBuilder: (context, index) {
                final category = _categories[index];
                final shown =
                    !_display.hiddenCategories.contains(category.key);
                return GroupedSwitchRow(
                  key: ValueKey<String>(category.key),
                  title: category.title,
                  subtitle: romanianCount(category.stationCount,
                      one: 'post', many: 'posturi'),
                  isOn: shown,
                  isFirst: index == 0,
                  isLast: index == _categories.length - 1,
                  onChanged: (on) =>
                      _apply(_display.withHidden(category.key, !on)),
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
        title: HomeCategoriesPage.title,
        child: Center(
          child: ConstrainedBox(
            constraints:
                const BoxConstraints(maxWidth: DesktopSettingsPanel.maxWidth),
            child: page,
          ),
        ),
      ),
    );
  }

  String get _note => switch (_display.categories) {
        HomeCategories.all => 'Poți păstra doar lista tuturor posturilor '
            '(„Pentru tine”) sau doar „Favorite”, sau poți ascunde unele '
            'categorii din filtru.',
        HomeCategories.forYouOnly => 'Pagina principală arată lista tuturor '
            'posturilor, fără secțiunea Favorite și fără filtrul de categorii.',
        HomeCategories.favoritesOnly => 'Pagina principală arată doar '
            'posturile favorite. Căutarea găsește în continuare toate posturile.',
        HomeCategories.hideSome => 'O categorie oprită dispare din filtru; '
            '„Favorite” oprit ascunde secțiunea. Posturile rămân în lista '
            'tuturor posturilor.',
      };
}
