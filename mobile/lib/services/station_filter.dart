import 'package:flutter/foundation.dart';

/// Which stations the app lists, chosen in Settings ("Posturi afișate").
enum StationFilterMode {
  /// Every station: the default.
  all('Toate', 'Se văd toate posturile.'),

  /// Every station but the ones the listener hid.
  hideSome('Ascunde unele', 'Alegi posturile care nu se mai văd.'),

  /// Only the stations the listener chose.
  onlySome('Doar unele', 'Alegi doar posturile care se văd.');

  const StationFilterMode(this.label, this.explanation);

  final String label;
  final String explanation;

  static StationFilterMode byName(String? name) => values.firstWhere(
        (mode) => mode.name == name,
        orElse: () => all,
      );
}

/// The listener's choice of stations: all of them, all but some, or only
/// some. Kept by station slug, which stays the same across catalog
/// reloads. Apple TV keeps the same setting (`StationFilter.swift`).
///
/// A station left out disappears from every list, favorites included, but
/// its favorite flag stays stored: shown again, it is a favorite again.
@immutable
class StationFilter {
  const StationFilter({
    this.mode = StationFilterMode.all,
    this.hidden = const [],
    this.only = const [],
  });

  final StationFilterMode mode;

  /// Slugs "Ascunde unele" hides, oldest first. Kept while another mode is
  /// on, so coming back finds the same choice.
  final List<String> hidden;

  /// Slugs "Doar unele" shows, kept like [hidden].
  final List<String> only;

  /// The slugs the current mode's picker marks.
  List<String> get picked => switch (mode) {
        StationFilterMode.all => const [],
        StationFilterMode.hideSome => hidden,
        StationFilterMode.onlySome => only,
      };

  StationFilter copyWith({
    StationFilterMode? mode,
    List<String>? hidden,
    List<String>? only,
  }) =>
      StationFilter(
        mode: mode ?? this.mode,
        hidden: hidden ?? this.hidden,
        only: only ?? this.only,
      );

  /// [slug] marked in the current mode's picker, or unmarked.
  StationFilter withPicked(String slug, bool isPicked) {
    List<String> toggled(List<String> slugs) => isPicked
        ? (slugs.contains(slug) ? slugs : [...slugs, slug])
        : [for (final s in slugs) if (s != slug) s];
    return switch (mode) {
      StationFilterMode.all => this,
      StationFilterMode.hideSome => copyWith(hidden: toggled(hidden)),
      StationFilterMode.onlySome => copyWith(only: toggled(only)),
    };
  }

  /// "Arată toate": the current mode's picker emptied, so every station
  /// shows again; the mode stays.
  StationFilter cleared() => switch (mode) {
        StationFilterMode.all => this,
        StationFilterMode.hideSome => copyWith(hidden: const []),
        StationFilterMode.onlySome => copyWith(only: const []),
      };

  /// [slug] hidden from the lists, or shown again, as the station's own
  /// "Ascunde stația" and "Readaugă" do, among [catalog]: in "Doar unele"
  /// that takes it out of the chosen ones, or puts it back. While nothing
  /// is left out ("Toate", or an empty "Doar unele"), hiding one starts
  /// "Ascunde unele" with that station alone, as the listener expects.
  StationFilter withHidden(
    String slug,
    bool isHidden,
    List<String> catalog,
  ) {
    if (isHidden && hiddenAmong(catalog).isEmpty) {
      return copyWith(mode: StationFilterMode.hideSome, hidden: [slug]);
    }
    return switch (mode) {
      StationFilterMode.onlySome => withPicked(slug, !isHidden),
      StationFilterMode.hideSome => withPicked(slug, isHidden),
      StationFilterMode.all => this,
    };
  }

  bool _shows(String slug) => switch (mode) {
        StationFilterMode.all => true,
        StationFilterMode.hideSome => !hidden.contains(slug),
        StationFilterMode.onlySome => only.contains(slug),
      };

  /// Whether, among [catalog], the choice leaves no station to show, so
  /// that every station shows instead: an empty "Doar unele", or every
  /// station hidden. Settings says so.
  bool showsAllForLackOfChoice(Iterable<String> catalog) =>
      mode != StationFilterMode.all &&
      catalog.isNotEmpty &&
      !catalog.any(_shows);

  /// The slugs to leave out of the lists, among [catalog] (every slug the
  /// catalog lists). "Ascunde unele" leaves out its hidden ones, also
  /// before the catalog is known; "Doar unele" every station it did not
  /// choose. Nothing when the choice would leave nothing to show.
  List<String> hiddenAmong(List<String> catalog) {
    if (mode == StationFilterMode.all) return const [];
    if (showsAllForLackOfChoice(catalog)) return const [];
    return switch (mode) {
      StationFilterMode.all => const [],
      StationFilterMode.hideSome => hidden,
      StationFilterMode.onlySome =>
        only.isEmpty ? const [] : [for (final s in catalog) if (!_shows(s)) s],
    };
  }

  @override
  bool operator ==(Object other) =>
      other is StationFilter &&
      other.mode == mode &&
      listEquals(other.hidden, hidden) &&
      listEquals(other.only, only);

  @override
  int get hashCode =>
      Object.hash(mode, Object.hashAll(hidden), Object.hashAll(only));
}
