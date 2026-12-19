import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import '../../services/home_display.dart';
import '../../services/station_data_service.dart';
import '../../utils/romanian_count.dart';
import '../home/tv_home_shelves.dart';
import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_sheet.dart';

/// A category of the home screen, as the picker lists it.
typedef TvCategory = ({String key, String title, int stationCount});

/// The home screen's categories, "Favorite" and "Pentru tine" among them,
/// as the stations shown fill them, in the home screen's order.
List<TvCategory> tvHomeCategories(StationDataService data) {
  final hidden = data.hiddenStationSlugs.value.toSet();
  final all = [
    for (final s in data.orderedStations.value)
      if (!hidden.contains(s.slug)) s,
  ];
  final shelves = TvHomeShelves.build(
    all: all,
    favorites: data.favoritesIn(all),
    groups: data.stationGroups.value,
    // One line for the stations without a category.
    perGridLine: all.length + 1,
  );
  return [
    for (final shelf in shelves)
      (
        key: shelf.categoryKey,
        title: shelf.title,
        stationCount: shelf.stations.length,
      ),
  ];
}

/// Opens the list of the home screen's categories, to pick the ones
/// "Ascunde unele" hides, as Apple TV's `CategoryPickerSheet`: a page of
/// its own, the first category in focus. A list, so no "Gata": Back
/// closes it.
Future<void> showTvCategoryPicker(BuildContext context) {
  return Navigator.of(context).push(PageRouteBuilder<void>(
    opaque: true,
    transitionDuration: const Duration(milliseconds: 200),
    pageBuilder: (context, _, __) => const _CategoryPicker(),
    transitionsBuilder: (context, animation, _, child) => SlideTransition(
      position: Tween(begin: const Offset(0, 0.05), end: Offset.zero)
          .animate(animation),
      child: child,
    ),
  ));
}

class _CategoryPicker extends StatefulWidget {
  const _CategoryPicker();

  @override
  State<_CategoryPicker> createState() => _CategoryPickerState();
}

class _CategoryPickerState extends State<_CategoryPicker> {
  final StationDataService _data = GetIt.instance<StationDataService>();
  StreamSubscription<HomeDisplay>? _subscription;
  late HomeDisplay _display = _data.homeDisplay.value;
  late final List<TvCategory> _categories = tvHomeCategories(_data);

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

  void _apply(HomeDisplay display) {
    setState(() => _display = display);
    unawaited(_data.setHomeDisplay(display));
  }

  bool get _hidesAll =>
      _categories.isNotEmpty &&
      _categories.every((c) => _display.hiddenCategories.contains(c.key));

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
            Expanded(
              child: ListView.builder(
                clipBehavior: Clip.none,
                padding: const EdgeInsets.only(bottom: 48),
                itemCount: _categories.length,
                itemBuilder: (context, index) {
                  final category = _categories[index];
                  final hidden =
                      _display.hiddenCategories.contains(category.key);
                  return _CategoryRow(
                    key: ValueKey<String>(category.key),
                    category: category,
                    isHidden: hidden,
                    autofocus: index == 0,
                    onSelect: () =>
                        _apply(_display.withHidden(category.key, !hidden)),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _side() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const TvSheetHeading(
          title: 'Categorii ascunse',
          explanation: 'Apasă pe o categorie ca să n-o mai vezi pe ecranul '
              'principal. Posturile ei rămân în celelalte categorii.',
        ),
        if (_hidesAll) ...[
          const SizedBox(height: 14),
          const Text('Toate sunt ascunse, așa că se văd toate.',
              style: TextStyle(
                  color: TvColors.recommended,
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600)),
        ],
        const SizedBox(height: 16),
        TvPillButton(
          label: 'Arată toate',
          icon: Icons.restart_alt_rounded,
          onPressed: () =>
              _apply(_display.copyWith(hiddenCategories: const {})),
        ),
        const SizedBox(height: 16),
        const Text('Apasă Înapoi ca să închizi.',
            style: TextStyle(color: TvColors.textTertiary, fontSize: 11)),
      ],
    );
  }
}

class _CategoryRow extends StatelessWidget {
  const _CategoryRow({
    super.key,
    required this.category,
    required this.isHidden,
    required this.autofocus,
    required this.onSelect,
  });

  final TvCategory category;
  final bool isHidden;
  final bool autofocus;
  final VoidCallback onSelect;

  @override
  Widget build(BuildContext context) {
    final count = romanianCount(category.stationCount,
        one: 'post', many: 'posturi');
    return TvFocusable(
      autofocus: autofocus,
      onSelect: onSelect,
      scrollIntoView: true,
      semanticLabel: '${category.title}, ${isHidden ? 'ascunsă' : 'afișată'}',
      builder: (context, focused, _) {
        final ink = focused ? const Color(0xFF1C1C1E) : Colors.white;
        return Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: AnimatedContainer(
            duration: TvLook.focusChange,
            height: 48,
            padding: const EdgeInsets.symmetric(horizontal: 14),
            decoration: BoxDecoration(
              color: focused ? Colors.white : const Color(0x1AFFFFFF),
              borderRadius: BorderRadius.circular(8),
            ),
            child: Row(
              children: [
                Expanded(
                  child: Text(category.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                          color: ink.withValues(alpha: isHidden ? 0.55 : 1),
                          fontSize: 14,
                          fontWeight: FontWeight.w500)),
                ),
                Text(count,
                    style: TextStyle(
                        color: ink.withValues(alpha: 0.6), fontSize: 12)),
                const SizedBox(width: 10),
                AnimatedOpacity(
                  opacity: isHidden ? 1 : 0,
                  duration: const Duration(milliseconds: 150),
                  child: Icon(Icons.visibility_off_rounded,
                      size: 18, color: focused ? TvColors.primary : ink),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
