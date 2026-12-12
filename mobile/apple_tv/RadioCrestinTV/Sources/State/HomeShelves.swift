import Foundation

/// One row of the home screen: a title over stations side by side.
struct StationShelf: Identifiable, Equatable {
    enum ID: Hashable {
        case favorites
        /// Every station in the phone's "Pentru tine" order.
        case forYou
        /// A category, by its id in the catalog.
        case group(Int)
        /// The stations no category row holds.
        case others
    }

    let id: ID
    let title: String
    let stations: [Station]
    /// The category's slug, for a category row.
    var groupSlug: String? = nil
    /// Settings' "Aranjare" set to "Grilă" (see `HomeDisplay`).
    var showsAsGrid = false

    /// Whether the stations stand in a grid, line under line, with no
    /// scrolling sideways: the stations without a category, at the end
    /// of the page, and every category in the "Grilă" layout. A row among
    /// the categories at first, the stations without one read as one more
    /// category; a grid closes the page with all of them in sight.
    var isGrid: Bool { showsAsGrid || id == .others }

    /// The id Settings keeps for a hidden category: the category's slug,
    /// which stays the same across catalog reloads.
    var categoryKey: String {
        groupSlug.map { "group-\($0)" } ?? id.categoryKey
    }
}

extension Array where Element == StationShelf {
    /// Where `stationId` stands on the home screen, as the band names it
    /// after previous / next: its first row, the one previous / next walk
    /// it in (`AppState.homeOrder`), and its place there: "Favorite · 3 din
    /// 3". Nil for a station no row shows.
    func place(of stationId: Int) -> String? {
        for shelf in self {
            guard let index = shelf.stations.firstIndex(where: { $0.id == stationId })
            else { continue }
            return "\(shelf.title) · \(index + 1) din \(shelf.stations.count)"
        }
        return nil
    }
}

/// One line of cards on the home screen: a row that scrolls sideways, or
/// one line of the grid (see `StationShelf.isGrid`).
struct ShelfLine: Identifiable, Equatable {
    struct ID: Hashable {
        let shelf: StationShelf.ID
        let index: Int
    }

    let id: ID
    /// The row the line is of, whole: previous / next walk all of it.
    let shelf: StationShelf
    /// The stations on this line.
    let stations: [Station]

    /// The first line of its row, the one under the row's title.
    var isFirst: Bool { id.index == 0 }

    /// The line as a row of its own, for the view that draws it.
    var shown: StationShelf {
        StationShelf(
            id: shelf.id, title: shelf.title, stations: stations,
            groupSlug: shelf.groupSlug, showsAsGrid: shelf.showsAsGrid
        )
    }
}

/// Which rows the home screen shows, and in what order.
enum HomeShelves {
    /// The categories shown first, in this order, wherever the catalog's
    /// order has them. The others follow in the catalog's order.
    static let firstGroupSlugs = [
        "general", "copii", "popular", "muzica", "predici",
    ]

    /// Categories without a row. "Gospel" held one station, which
    /// "International" shows too. A station that only such a category
    /// holds stands with the stations without a category.
    static let hiddenGroupSlugs: Set<String> = ["gospel"]

    /// Categories shown in another one's row instead of their own, by
    /// slug: "Biblia", two stations of sermons and readings, stands in
    /// "Predici". Its stations come last there, after the row's own, so
    /// the row reads as "Predici" first. While the catalog has no such
    /// other category, the category keeps its own row, so its stations
    /// are not lost.
    static let mergedGroupSlugs = ["biblia": "predici"]

    /// Categories whose stations stand in their own row only, by slug:
    /// "Popular", folk music, which has listeners of its own. Five of
    /// its six stations stood in "Muzica" too, the row under it, and
    /// one in "General" and "Emisiuni" as well: the same cards twice on
    /// one screen. While the catalog has no such category with stations,
    /// they stay in the other rows, so none is lost.
    static let exclusiveGroupSlugs: Set<String> = ["popular"]

    /// The rows, top to bottom: the favorites, "Pentru tine", the
    /// categories (`firstGroupSlugs` first), then the stations without a
    /// category.
    ///
    /// "Pentru tine" holds every station in the phone's order of that
    /// name (`StationSort.recommended`): the station of the day, the ones
    /// played most, then the rest by listeners and reviews. Like the
    /// phone's list it keeps the favorites, after the stations it pins.
    /// Its stations are not taken out of the categories, so the stations
    /// without one still have the last row.
    ///
    /// "Favorite" is always there, first, even without stations: the
    /// screen gives an empty row no room, and keeps it mounted so the
    /// last favorite can leave it gracefully (see `StationShelfRow`). A
    /// row without stations is otherwise left out.
    ///
    /// The stations played lately had a row too ("Recente", a tab
    /// before the rows). It showed the favorites a second time for a
    /// listener who has them, and moved its cards at every play; what it
    /// was opened for, the station played last, is what the hero shows
    /// at launch (`HomeHeroStation`). "Favorite" is the listener's one
    /// row: stations they chose, in the order they chose them.
    ///
    /// - Parameters:
    ///   - all: every station, in the order chosen in Settings. Every
    ///     category row keeps that order, so a station holds the same
    ///     place relative to the others in each.
    ///   - forYou: every station in the "Pentru tine" order.
    static func build(
        all: [Station],
        favorites: [Station],
        forYou: [Station] = [],
        groups: [StationGroup]
    ) -> [StationShelf] {
        let categories = categories(of: groups, among: all)
        var shelves = [
            StationShelf(
                id: .favorites, title: "Favorite", stations: favorites
            ),
        ]
        if !forYou.isEmpty {
            shelves.append(StationShelf(
                id: .forYou,
                title: StationSort.recommended.label,
                stations: forYou
            ))
        }
        shelves += categories

        let filed = categories.reduce(into: Set<Int>()) { ids, shelf in
            ids.formUnion(shelf.stations.map(\.id))
        }
        let others = all.filter { !filed.contains($0.id) }
        if !others.isEmpty {
            shelves.append(StationShelf(
                id: .others,
                // Without categories (a catalog saved before them, or an
                // answer without them) it is the one row of stations.
                title: categories.isEmpty ? "Toate posturile" : "Alte posturi",
                stations: others
            ))
        }
        return shelves
    }

    /// The rows line by line, as the page shows them: a row is one line,
    /// and a grid as many as it takes with `perLine` stations in each.
    /// A row without stations is one empty line, which the screen keeps
    /// mounted.
    static func lines(
        of shelves: [StationShelf],
        perLine: Int
    ) -> [ShelfLine] {
        shelves.flatMap { shelf -> [ShelfLine] in
            let stations = shelf.stations
            guard shelf.isGrid, perLine > 0, stations.count > perLine else {
                return [ShelfLine(
                    id: .init(shelf: shelf.id, index: 0),
                    shelf: shelf,
                    stations: stations
                )]
            }
            let starts = stride(from: 0, to: stations.count, by: perLine)
            return starts.enumerated().map { index, start in
                let end = min(start + perLine, stations.count)
                return ShelfLine(
                    id: .init(shelf: shelf.id, index: index),
                    shelf: shelf,
                    stations: Array(stations[start..<end])
                )
            }
        }
    }

    /// The categories as rows, as the phone's filter sheet offers them
    /// (`StationGroupCategories.compute`): by `order`, equal orders in the
    /// API's sequence; without a category that holds none of `stations`,
    /// and without one that holds every grouped station (the API's "all"
    /// group), nor the hidden ones. A category of `mergedGroupSlugs`
    /// gives its stations to the other one's row, and one of
    /// `exclusiveGroupSlugs` takes its stations out of every other row.
    /// Then `firstGroupSlugs` move up.
    private static func categories(
        of groups: [StationGroup],
        among stations: [Station]
    ) -> [StationShelf] {
        let known = Set(stations.map(\.id))
        let ordered = groups.enumerated()
            .sorted {
                ($0.element.order, $0.offset) < ($1.element.order, $1.offset)
            }
            .map { entry in
                Category(
                    group: entry.element,
                    ids: entry.element.stationIds.intersection(known)
                )
            }
        let grouped = ordered.reduce(into: Set<Int>()) { $0.formUnion($1.ids) }
        var merged = ordered
        for (slug, otherSlug) in mergedGroupSlugs {
            guard let from = merged.firstIndex(where: {
                $0.group.slug == slug
            }), merged.contains(where: { $0.group.slug == otherSlug })
            else { continue }
            let ids = merged.remove(at: from).all
            if let into = merged.firstIndex(where: {
                $0.group.slug == otherSlug
            }) {
                merged[into].guests.formUnion(ids)
            }
        }
        let kept = merged.filter {
            !$0.all.isEmpty
                && $0.all.count != grouped.count
                && !hiddenGroupSlugs.contains($0.group.slug)
        }
        let exclusive = kept
            .filter { exclusiveGroupSlugs.contains($0.group.slug) }
            .reduce(into: Set<Int>()) { $0.formUnion($1.all) }
        let shown = kept.compactMap { entry -> Category? in
            guard !exclusiveGroupSlugs.contains(entry.group.slug) else {
                return entry
            }
            var entry = entry
            entry.ids.subtract(exclusive)
            entry.guests.subtract(exclusive)
            return entry.all.isEmpty ? nil : entry
        }
        let first = firstGroupSlugs.compactMap { slug in
            shown.first { $0.group.slug == slug }
        }
        let rest = shown.filter { !firstGroupSlugs.contains($0.group.slug) }
        return (first + rest).map { entry in
            let guests = entry.guests.subtracting(entry.ids)
            return StationShelf(
                id: .group(entry.group.id),
                title: entry.group.name,
                stations: stations.filter { entry.ids.contains($0.id) }
                    + stations.filter { guests.contains($0.id) },
                groupSlug: entry.group.slug
            )
        }
    }

    /// A category on its way to a row.
    private struct Category {
        let group: StationGroup
        /// Its own stations.
        var ids: Set<Int>
        /// The stations of the categories shown in its row
        /// (`mergedGroupSlugs`), which come after its own.
        var guests: Set<Int> = []

        var all: Set<Int> { ids.union(guests) }
    }
}
