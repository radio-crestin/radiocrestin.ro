import 'package:flutter/foundation.dart';

import '../utils/romanian_count.dart';
import 'default_settings.dart';

/// How the station lists are laid out (Settings' "Aranjare").
enum HomeLayout {
  /// The Android TV rows that scroll sideways, the phone's list: the app
  /// as it always was.
  rows('Rânduri', 'Fiecare categorie pe un rând care se derulează în '
      'lateral.', 'Listă', 'Posturile unul sub altul, cu melodia lor.'),

  /// Every category as a grid of whole lines; on the phone, the stations
  /// as a grid of logos.
  grid('Grilă', 'Fiecare categorie ca o grilă, cu toate posturile la '
      'vedere. „Favorite” rămâne un rând, ca să le poți muta.', 'Grilă',
      'Posturile ca o grilă de sigle, mai multe pe ecran.');

  const HomeLayout(
      this.tvLabel, this.tvExplanation, this.phoneLabel, this.phoneExplanation);

  final String tvLabel;
  final String tvExplanation;
  final String phoneLabel;
  final String phoneExplanation;

  static HomeLayout byName(String? name) =>
      values.firstWhere((v) => v.name == name, orElse: () => rows);
}

/// Which categories show (Settings' "Categorii"). "Favorite" and "Pentru
/// tine" are categories too.
enum HomeCategories {
  all('Toate', 'Favorite, Pentru tine și toate categoriile.'),
  forYouOnly('Doar Pentru tine',
      'Toate posturile, într-o singură listă, în ordinea „Pentru tine”.'),
  favoritesOnly('Doar Favorite', 'Doar posturile tale favorite.'),
  hideSome('Ascunde unele', 'Alegi categoriile care nu se mai văd.');

  const HomeCategories(this.label, this.explanation);

  final String label;
  final String explanation;

  static HomeCategories byName(String? name) =>
      values.firstWhere((v) => v.name == name, orElse: () => all);
}

/// The listener's "Aranjare" and "Categorii", applied after the station
/// filter (`StationFilter`). Apple TV keeps the same setting
/// (`HomeDisplay.swift`); its category keys are the same: "favorites",
/// "for-you", "others" and "group-<slug>".
@immutable
class HomeDisplay {
  const HomeDisplay({
    this.layout = HomeLayout.rows,
    this.categories = HomeCategories.all,
    this.hiddenCategories = const {},
  });

  /// "Aranjare" until the listener picks one: PostHog's
  /// `default-home-layout`, else rows (Apple TV reads the same flag).
  static final layoutDefault = FlagDefault(
    flagKey: 'default-home-layout',
    builtInDefault: HomeLayout.rows,
    fromVariant: FlagVariants.named(HomeLayout.values),
  );

  /// "Categorii" until the listener picks: `default-home-categories`, else
  /// all of them.
  static final categoriesDefault = FlagDefault(
    flagKey: 'default-home-categories',
    builtInDefault: HomeCategories.all,
    fromVariant: FlagVariants.named(HomeCategories.values),
  );

  /// The layout and categories before the listener picks any.
  static HomeDisplay get byDefault => HomeDisplay(
        layout: layoutDefault.value,
        categories: categoriesDefault.value,
      );

  static const favoritesKey = 'favorites';
  static const forYouKey = 'for-you';
  static const othersKey = 'others';

  static String groupKey(String slug) => 'group-$slug';

  final HomeLayout layout;
  final HomeCategories categories;

  /// Category keys "Ascunde unele" hides. Kept while another choice is on.
  final Set<String> hiddenCategories;

  HomeDisplay copyWith({
    HomeLayout? layout,
    HomeCategories? categories,
    Set<String>? hiddenCategories,
  }) =>
      HomeDisplay(
        layout: layout ?? this.layout,
        categories: categories ?? this.categories,
        hiddenCategories: hiddenCategories ?? this.hiddenCategories,
      );

  /// The category of [key] hidden, or shown again.
  HomeDisplay withHidden(String key, bool hidden) => copyWith(
        hiddenCategories: hidden
            ? {...hiddenCategories, key}
            : {...hiddenCategories}..remove(key),
      );

  /// Whether the category of [key] shows, before the "nothing left shows
  /// them all" rule of [chosen].
  bool showsCategory(String key) => switch (categories) {
        HomeCategories.all => true,
        HomeCategories.forYouOnly => key == forYouKey,
        HomeCategories.favoritesOnly => key == favoritesKey,
        HomeCategories.hideSome => !hiddenCategories.contains(key),
      };

  /// [categories] (each with its key and whether it holds stations) as
  /// the choice keeps them. Hiding every category shows them all, as the
  /// station filter does.
  List<T> chosen<T>(
    List<T> all, {
    required String Function(T) keyOf,
    required bool Function(T) hasStations,
  }) {
    final kept = all.where((c) => showsCategory(keyOf(c))).toList();
    if (categories == HomeCategories.hideSome && !kept.any(hasStations)) {
      return all;
    }
    return kept;
  }

  /// Whether only "Favorite" shows, and it is empty: the screen then says
  /// how to add one.
  bool showsNoFavorites(int favoriteCount) =>
      categories == HomeCategories.favoritesOnly && favoriteCount == 0;

  /// Settings' value for "Categorii": "Toate", "Doar Favorite", "2 ascunse".
  String get categoriesSummary => switch (categories) {
        HomeCategories.hideSome when hiddenCategories.isEmpty => 'Toate',
        HomeCategories.hideSome => romanianCount(hiddenCategories.length,
            one: 'ascunsă', many: 'ascunse'),
        _ => categories.label,
      };

  Map<String, Object> toJson() => {
        'layout': layout.name,
        'categories': categories.name,
        'hidden': hiddenCategories.toList(),
      };

  static HomeDisplay fromJson(Map<String, dynamic> json) => HomeDisplay(
        layout: HomeLayout.byName(json['layout'] as String?),
        categories: HomeCategories.byName(json['categories'] as String?),
        hiddenCategories: {
          for (final key in (json['hidden'] as List? ?? const [])) '$key',
        },
      );

  @override
  bool operator ==(Object other) =>
      other is HomeDisplay &&
      other.layout == layout &&
      other.categories == categories &&
      setEquals(other.hiddenCategories, hiddenCategories);

  @override
  int get hashCode => Object.hash(
      layout, categories, Object.hashAllUnordered(hiddenCategories));
}
