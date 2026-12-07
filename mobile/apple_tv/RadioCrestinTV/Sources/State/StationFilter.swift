import Foundation

/// Which stations the app shows, chosen in Settings ("Posturi afișate"):
/// all of them, all but some, or only some. A hidden station leaves every
/// list: the home rows, "Favorite", "Pentru tine", previous / next and the
/// Top Shelf. Kept by station slug, which stays the same across catalog
/// reloads, unlike a list position. The phone and Android TV apps keep the
/// same setting (`StationFilter` in `lib/services/station_filter.dart`).
struct StationFilter: Equatable, Codable {
    enum Mode: String, CaseIterable, Codable, Identifiable {
        /// Every station, as before the setting existed.
        case all
        /// Every station but the ones in `hidden`.
        case hideSome
        /// Only the stations in `only`.
        case onlySome

        var id: String { rawValue }

        var label: String {
            switch self {
            case .all: "Toate"
            case .hideSome: "Ascunde unele"
            case .onlySome: "Doar unele"
            }
        }

        var explanation: String {
            switch self {
            case .all: "Se văd toate posturile."
            case .hideSome: "Alegi posturile care nu se mai văd."
            case .onlySome: "Alegi singurele posturi care se văd."
            }
        }
    }

    var mode: Mode = .all
    /// Slugs "Ascunde unele" hides. Kept while another mode is on, so
    /// coming back finds the same choice.
    var hidden: Set<String> = []
    /// Slugs "Doar unele" shows, kept like `hidden`.
    var only: Set<String> = []

    /// The slugs the current mode's picker marks.
    var picked: Set<String> {
        switch mode {
        case .all: []
        case .hideSome: hidden
        case .onlySome: only
        }
    }

    /// Marks `slug` in the current mode's picker, or unmarks it.
    mutating func togglePicked(_ slug: String) {
        switch mode {
        case .all: return
        case .hideSome: hidden.formSymmetricDifference([slug])
        case .onlySome: only.formSymmetricDifference([slug])
        }
    }

    /// "Arată toate": the current mode's picker emptied, so every station
    /// shows again; the mode stays.
    mutating func clearPicked() {
        switch mode {
        case .all: return
        case .hideSome: hidden = []
        case .onlySome: only = []
        }
    }

    /// Whether `slug` shows, before the empty-list guard of `apply`.
    func shows(_ slug: String) -> Bool {
        switch mode {
        case .all: true
        case .hideSome: !hidden.contains(slug)
        case .onlySome: only.contains(slug)
        }
    }

    /// The stations of `catalog` that show, in its order. When none would
    /// (an empty "Doar unele", or every station hidden), all of them show:
    /// the app never turns into an empty page.
    func apply(_ catalog: [Station]) -> [Station] {
        guard mode != .all else { return catalog }
        let shown = catalog.filter { shows($0.slug) }
        return shown.isEmpty ? catalog : shown
    }

    /// Whether, among `catalog`, the choice leaves nothing to show, so
    /// that every station shows instead (see `apply`). Settings says so.
    func showsAllForLackOfChoice(among catalog: [Station]) -> Bool {
        mode != .all && !catalog.isEmpty
            && !catalog.contains { shows($0.slug) }
    }

    /// Settings' value for the row: "Toate", "3 ascunse", "Doar 5".
    var summary: String {
        switch mode {
        case .all: "Toate"
        case .hideSome where hidden.isEmpty: "Toate"
        case .hideSome: RomanianCount.phrase(hidden.count, one: "ascuns", many: "ascunse")
        case .onlySome where only.isEmpty: "Toate"
        case .onlySome: "Doar \(only.count)"
        }
    }
}

/// Saves the listener's `StationFilter` on this device.
struct StationFilterStore {
    static let key = "tv.stationFilter"
    let defaults: UserDefaults

    func load() -> StationFilter {
        guard let data = defaults.data(forKey: Self.key),
              let filter = try? JSONDecoder().decode(StationFilter.self, from: data)
        else { return StationFilter() }
        return filter
    }

    func save(_ filter: StationFilter) {
        guard let data = try? JSONEncoder().encode(filter) else { return }
        defaults.set(data, forKey: Self.key)
    }
}
