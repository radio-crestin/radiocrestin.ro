import 'package:flutter/widgets.dart';

/// The focus of the Android TV home screen: one node per control and per
/// card, and what each row remembers.
///
/// Apple TV's focus engine keeps, per row, the card last in focus, and the
/// row's scroll: coming back to a row lands on it. This keeps the same,
/// so the rows behave alike on both TVs.
class TvHomeFocus {
  final previous = FocusNode(debugLabel: 'hero-previous');
  final play = FocusNode(debugLabel: 'hero-play');
  final next = FocusNode(debugLabel: 'hero-next');
  final player = FocusNode(debugLabel: 'corner-player');
  final settings = FocusNode(debugLabel: 'corner-settings');

  final Map<String, FocusNode> _cards = {};
  final Map<String, ScrollController> _rows = {};

  /// The index of the card last in focus, per row.
  final Map<String, int> remembered = {};

  /// The key the shell keeps to land here again: `hero-play` or
  /// `<row id>/<station id>`.
  static String cardKey(String rowId, int stationId) => '$rowId/$stationId';

  FocusNode card(String rowId, int stationId) => _cards.putIfAbsent(
        cardKey(rowId, stationId),
        () => FocusNode(debugLabel: cardKey(rowId, stationId)),
      );

  ScrollController row(String rowId) =>
      _rows.putIfAbsent(rowId, ScrollController.new);

  /// Lets go of the nodes and scrolls of cards and rows no longer shown,
  /// once the frame that removed them is over.
  void keepOnly({required Set<String> cards, required Set<String> rows}) {
    final goneCards = _cards.keys.where((k) => !cards.contains(k)).toList();
    final goneRows = _rows.keys.where((k) => !rows.contains(k)).toList();
    if (goneCards.isEmpty && goneRows.isEmpty) return;
    final nodes = [for (final k in goneCards) _cards.remove(k)!];
    final scrolls = [for (final k in goneRows) _rows.remove(k)!];
    goneRows.forEach(remembered.remove);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      for (final node in nodes) {
        node.dispose();
      }
      for (final scroll in scrolls) {
        scroll.dispose();
      }
    });
  }

  void dispose() {
    for (final node in [previous, play, next, player, settings]) {
      node.dispose();
    }
    for (final node in _cards.values) {
      node.dispose();
    }
    for (final scroll in _rows.values) {
      scroll.dispose();
    }
  }
}
