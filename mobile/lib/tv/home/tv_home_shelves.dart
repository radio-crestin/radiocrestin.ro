import '../../queries/getStations.graphql.dart';
import '../../services/station_sort_service.dart';
import '../../types/Station.dart';

/// Which row a station card stands in.
enum TvShelfKind { favorites, forYou, category, others }

/// One row of the Android TV home screen: a title over stations side by
/// side, or one line of the closing grid.
class TvShelf {
  const TvShelf({
    required this.id,
    required this.kind,
    required this.title,
    required this.stations,
    this.groupSlug,
    this.lineIndex = 0,
  });

  /// Stable across rebuilds: the row's focus memory and scroll position
  /// are kept under it.
  final String id;
  final TvShelfKind kind;
  final String title;
  final List<Station> stations;

  /// The category's slug, for a category row.
  final String? groupSlug;

  /// The line of the grid ([TvShelfKind.others]); the title shows over
  /// the first only.
  final int lineIndex;

  bool get showsTitle => lineIndex == 0;

  /// A grid line does not scroll sideways.
  bool get isGridLine => kind == TvShelfKind.others;
}

/// The rows of the home screen, as Apple TV's `HomeShelves` builds them.
///
/// Top to bottom: "Favorite" (always, even empty), "Pentru tine" (every
/// station), the categories ([firstGroupSlugs] first, the others in the
/// catalog's order), then the stations no category holds, in a grid
/// ("Alte posturi"). Every row keeps [all]'s order. Keep the two in step:
/// `HomeShelves.swift`.
abstract final class TvHomeShelves {
  static const firstGroupSlugs = [
    'general',
    'copii',
    'popular',
    'muzica',
    'predici',
  ];

  /// Categories without a row: "Gospel" held one station, which
  /// "International" shows too.
  static const hiddenGroupSlugs = {'gospel'};

  /// Categories shown in another one's row, after its own stations.
  static const mergedGroupSlugs = {'biblia': 'predici'};

  /// Categories whose stations stand in their own row only.
  static const exclusiveGroupSlugs = {'popular'};

  /// How many of a station's categories the hero names.
  static const categoriesNamed = 2;

  /// [all] is the phone's "Pentru tine" order
  /// (`StationDataService.orderedStations`, made once a session by
  /// `StationSortService`), so its row is [all] itself: the station of the
  /// day, the five played most (without the favorites), then the rest by
  /// listeners and reviews, the favorites among them, as on the phone.
  static List<TvShelf> build({
    required List<Station> all,
    required List<Station> favorites,
    required List<Query$GetStations$station_groups> groups,
    required int perGridLine,
  }) {
    final categories = _categories(groups, all);
    final filed = {
      for (final shelf in categories)
        for (final station in shelf.stations) station.id as int,
    };
    final others = all.where((s) => !filed.contains(s.id)).toList();
    return [
      TvShelf(
        id: 'favorites',
        kind: TvShelfKind.favorites,
        title: 'Favorite',
        stations: favorites,
      ),
      TvShelf(
        id: 'for-you',
        kind: TvShelfKind.forYou,
        title: StationSortLabels.labels[StationSortOption.recommended]!,
        stations: all,
      ),
      ...categories,
      ..._gridLines(
        others,
        title: categories.isEmpty ? 'Toate posturile' : 'Alte posturi',
        perLine: perGridLine,
      ),
    ];
  }

  /// The titles of the first category rows that hold [stationId], for the
  /// hero's line ("General · Muzica").
  static List<String> categoryNames(int stationId, List<TvShelf> shelves) => [
        for (final shelf in shelves)
          if (shelf.kind == TvShelfKind.category &&
              shelf.stations.any((s) => s.id == stationId))
            shelf.title,
      ].take(categoriesNamed).toList();

  static List<TvShelf> _gridLines(
    List<Station> stations, {
    required String title,
    required int perLine,
  }) {
    if (stations.isEmpty) return const [];
    final lines = <TvShelf>[];
    for (var start = 0; start < stations.length; start += perLine) {
      final end = (start + perLine).clamp(0, stations.length);
      lines.add(TvShelf(
        id: 'others-${lines.length}',
        kind: TvShelfKind.others,
        title: title,
        stations: stations.sublist(start, end),
        lineIndex: lines.length,
      ));
    }
    return lines;
  }

  static List<TvShelf> _categories(
    List<Query$GetStations$station_groups> groups,
    List<Station> stations,
  ) {
    final known = {for (final s in stations) s.id as int};
    final ordered = [for (var i = 0; i < groups.length; i++) (i, groups[i])]
      ..sort((a, b) {
        final byOrder = a.$2.order.compareTo(b.$2.order);
        return byOrder != 0 ? byOrder : a.$1.compareTo(b.$1);
      });
    var entries = [
      for (final (_, group) in ordered)
        _Category(group, {
          for (final link in group.station_to_station_groups)
            if (known.contains(link.station_id)) link.station_id,
        }),
    ];
    final grouped = {for (final e in entries) ...e.ids};
    entries = _merge(entries);
    entries = entries
        .where((e) =>
            e.all.isNotEmpty &&
            e.all.length != grouped.length &&
            !hiddenGroupSlugs.contains(e.group.slug))
        .toList();
    entries = _keepExclusive(entries);
    final first = [
      for (final slug in firstGroupSlugs)
        ...entries.where((e) => e.group.slug == slug),
    ];
    final rest = entries.where((e) => !firstGroupSlugs.contains(e.group.slug));
    return [
      for (final e in [...first, ...rest])
        TvShelf(
          id: 'group-${e.group.id}',
          kind: TvShelfKind.category,
          title: e.group.name,
          groupSlug: e.group.slug,
          stations: [
            ...stations.where((s) => e.ids.contains(s.id)),
            ...stations
                .where((s) => e.guests.contains(s.id) && !e.ids.contains(s.id)),
          ],
        ),
    ];
  }

  static List<_Category> _merge(List<_Category> entries) {
    final merged = [...entries];
    for (final MapEntry(key: slug, value: into) in mergedGroupSlugs.entries) {
      final from = merged.indexWhere((e) => e.group.slug == slug);
      final target = merged.indexWhere((e) => e.group.slug == into);
      if (from < 0 || target < 0) continue;
      merged[target].guests.addAll(merged[from].all);
      merged.removeAt(from);
    }
    return merged;
  }

  static List<_Category> _keepExclusive(List<_Category> entries) {
    final exclusive = {
      for (final e in entries)
        if (exclusiveGroupSlugs.contains(e.group.slug)) ...e.all,
    };
    return [
      for (final e in entries)
        if (exclusiveGroupSlugs.contains(e.group.slug))
          e
        else
          _Category(
            e.group,
            e.ids.difference(exclusive),
            e.guests.difference(exclusive),
          ),
    ].where((e) => e.all.isNotEmpty).toList();
  }
}

class _Category {
  _Category(this.group, this.ids, [Set<int>? guests]) : guests = guests ?? {};

  final Query$GetStations$station_groups group;
  final Set<int> ids;

  /// The stations of the categories shown in its row (`mergedGroupSlugs`).
  final Set<int> guests;

  Set<int> get all => {...ids, ...guests};
}
