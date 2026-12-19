import Foundation

/// A station as the Top Shelf shows it: its name over its logo.
struct TopShelfStation: Codable, Equatable {
    let slug: String
    let title: String
    /// The station's logo, not the song's picture: the system keeps the
    /// pictures it loaded for a while, and a song lasts minutes.
    let logoURL: URL?
}

/// What the Top Shelf lists, over the app's icon on Apple TV's home
/// screen: the listener's favorites, in their order, then the stations
/// played lately that are not among them, as Android TV's channel lists
/// the favorites on its home screen.
///
/// The app writes it (`TopShelfStore`) whenever either list changes; the
/// Top Shelf extension, a process of its own that may run while the app
/// does not, reads it.
struct TopShelfStations: Codable, Equatable {
    var favorites: [TopShelfStation] = []
    var recents: [TopShelfStation] = []

    /// The stations played lately, at most: the shelf is about the
    /// favorites, and the last few are the ones a listener goes back to.
    static let maxRecents = 10

    var isEmpty: Bool { favorites.isEmpty && recents.isEmpty }

    init(favorites: [TopShelfStation] = [], recents: [TopShelfStation] = []) {
        self.favorites = favorites
        let favoriteSlugs = Set(favorites.map(\.slug))
        self.recents = Array(
            recents.filter { !favoriteSlugs.contains($0.slug) }
                .prefix(Self.maxRecents)
        )
    }
}

/// Keeps `TopShelfStations` where both the app and its Top Shelf
/// extension reach it: the App Group the phone app already shares with
/// its widgets, which the tvOS app, under the same App ID, has too.
struct TopShelfStore {
    static let appGroup = "group.com.radiocrestinsoftware.radioApp"
    private static let key = "tv.topShelfStations"

    /// Nil when the App Group is missing from the build's entitlements:
    /// then nothing is kept, and the Top Shelf shows its static picture.
    private let defaults: UserDefaults?

    init(defaults: UserDefaults? = UserDefaults(suiteName: appGroup)) {
        self.defaults = defaults
    }

    func load() -> TopShelfStations {
        guard let data = defaults?.data(forKey: Self.key),
              let stations = try? JSONDecoder().decode(
                  TopShelfStations.self, from: data
              )
        else { return TopShelfStations() }
        return stations
    }

    /// Saves `stations`. Returns whether they differ from those saved,
    /// the only time the system needs to ask the extension again.
    @discardableResult
    func save(_ stations: TopShelfStations) -> Bool {
        guard let defaults, stations != load(),
              let data = try? JSONEncoder().encode(stations)
        else { return false }
        defaults.set(data, forKey: Self.key)
        return true
    }
}
