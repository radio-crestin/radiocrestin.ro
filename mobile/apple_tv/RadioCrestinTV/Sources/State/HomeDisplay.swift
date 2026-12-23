import Foundation

/// How the home screen lays out its rows, chosen in Settings next to
/// "Posturi afișate": rows or grids ("Aranjare"), and which categories
/// show ("Categorii"). `AppState.homeShelves` applies it after the station
/// filter (`StationFilter`), so previous / next walk what shows. Android
/// TV keeps the same setting (`lib/services/home_display.dart`).
struct HomeDisplay: Equatable, Codable {
    enum Layout: String, CaseIterable, Codable, Identifiable {
        /// Rows that scroll sideways, the stations without a category in a
        /// closing grid: the home screen as it always was.
        case rows
        /// Every category as a grid of whole lines, its title once.
        case grid

        var id: String { rawValue }

        var label: String {
            switch self {
            case .rows: "Rânduri"
            case .grid: "Grilă"
            }
        }

        var explanation: String {
            switch self {
            case .rows: "Fiecare categorie pe un rând care se derulează în lateral."
            case .grid: "Fiecare categorie ca o grilă, cu toate posturile la vedere. „Favorite” rămâne un rând, ca să le poți muta."
            }
        }
    }

    enum Categories: String, CaseIterable, Codable, Identifiable {
        case all
        case forYouOnly
        case favoritesOnly
        /// Every category but the ones in `hiddenCategories`.
        case hideSome

        var id: String { rawValue }

        var label: String {
            switch self {
            case .all: "Toate"
            case .forYouOnly: "Doar Pentru tine"
            case .favoritesOnly: "Doar Favorite"
            case .hideSome: "Ascunde unele"
            }
        }

        var explanation: String {
            switch self {
            case .all: "Favorite, Pentru tine și toate categoriile."
            case .forYouOnly: "Un singur rând, cu toate posturile în ordinea „Pentru tine”."
            case .favoritesOnly: "Doar posturile tale favorite."
            case .hideSome: "Alegi categoriile care nu se mai văd."
            }
        }
    }

    var layout: Layout = .rows
    var categories: Categories = .all

    /// "Aranjare" until the listener picks one: PostHog's
    /// `default-home-layout`, else rows (the phone and Android TV read the
    /// same flag).
    static let layoutDefault = SettingDefault(flagKey: "default-home-layout", builtIn: Layout.rows)
    /// "Categorii" until the listener picks: `default-home-categories`,
    /// else all of them.
    static let categoriesDefault = SettingDefault(
        flagKey: "default-home-categories", builtIn: Categories.all)
    /// `StationShelf.categoryKey`s "Ascunde unele" hides. Kept while
    /// another choice is on.
    var hiddenCategories: Set<String> = []

    /// `shelves`, every row the stations shown fill, as the choice shows
    /// them: only the chosen categories, then laid out. Hiding every
    /// category shows them all, as the station filter does.
    func arrange(_ shelves: [StationShelf]) -> [StationShelf] {
        let chosen = chosenCategories(of: shelves)
        guard layout == .grid else { return chosen }
        // "Favorite" stays a row: moving a favorite carries it sideways.
        return chosen.map { shelf in
            var shelf = shelf
            shelf.showsAsGrid = shelf.id != .favorites
            return shelf
        }
    }

    private func chosenCategories(of shelves: [StationShelf]) -> [StationShelf] {
        switch categories {
        case .all:
            return shelves
        case .forYouOnly:
            return shelves.filter { $0.id == .forYou }
        case .favoritesOnly:
            return shelves.filter { $0.id == .favorites }
        case .hideSome:
            let kept = shelves.filter { !hiddenCategories.contains($0.categoryKey) }
            return kept.contains { !$0.stations.isEmpty } ? kept : shelves
        }
    }

    /// Whether the home screen shows only "Favorite", and it is empty:
    /// it then says how to add one.
    func showsNoFavorites(in shelves: [StationShelf]) -> Bool {
        categories == .favoritesOnly && !shelves.contains { !$0.stations.isEmpty }
    }

    /// Whether the home screen shows "Favorite" at all, which the Top
    /// Shelf follows.
    var showsFavorites: Bool {
        switch categories {
        case .all, .favoritesOnly: true
        case .forYouOnly: false
        case .hideSome: !hiddenCategories.contains(StationShelf.ID.favorites.categoryKey)
        }
    }

    /// Settings' value for "Categorii": "Toate", "Doar Favorite", "2 ascunse".
    var categoriesSummary: String {
        switch categories {
        case .hideSome where hiddenCategories.isEmpty: "Toate"
        case .hideSome: RomanianCount.phrase(hiddenCategories.count, one: "ascunsă", many: "ascunse")
        default: categories.label
        }
    }
}

/// Saves the listener's `HomeDisplay` on this device.
struct HomeDisplayStore {
    static let key = "tv.homeDisplay"
    let defaults: UserDefaults

    /// The listener's layout and categories, or else the defaults from
    /// PostHog.
    func load() -> HomeDisplay {
        guard let data = defaults.data(forKey: Self.key),
              let display = try? JSONDecoder().decode(HomeDisplay.self, from: data)
        else {
            return HomeDisplay(
                layout: HomeDisplay.layoutDefault.value(in: defaults),
                categories: HomeDisplay.categoriesDefault.value(in: defaults)
            )
        }
        return display
    }

    func save(_ display: HomeDisplay) {
        guard let data = try? JSONEncoder().encode(display) else { return }
        defaults.set(data, forKey: Self.key)
    }
}

extension StationShelf.ID {
    /// The id kept for a hidden category: stable across launches, unlike a
    /// category's id, which the catalog may change.
    var categoryKey: String {
        switch self {
        case .favorites: "favorites"
        case .forYou: "for-you"
        case .others: "others"
        case .group(let id): "group-\(id)"
        }
    }
}
