import XCTest
@testable import RadioCrestinTV

/// A Top Shelf item's link plays its station as a press on the station's
/// card does, in the row the card stands in: "Favorite" for a favorite,
/// else its category's, whose order previous / next then walk.
///
/// The favorites come from a save: toggling one would send a PostHog
/// event, and the test host app sets PostHog up with the production
/// project.
@MainActor
final class StationLinkRoutingTests: XCTestCase {

    func test_a_favorite_plays_in_the_favorites_row() async throws {
        let appState = try await loadedAppState(favorites: ["b"])

        let linked = try XCTUnwrap(appState.linkedStation(slug: "b"))

        XCTAssertEqual(linked.station.id, 2)
        XCTAssertEqual(linked.shelf?.id, .favorites)
    }

    func test_another_station_plays_in_its_category_row() async throws {
        let appState = try await loadedAppState(favorites: ["b"])

        let linked = try XCTUnwrap(appState.linkedStation(slug: "c"))

        XCTAssertEqual(linked.station.id, 3)
        XCTAssertEqual(linked.shelf?.id, .group(7))
        XCTAssertEqual(linked.shelf?.stations.map(\.id), [1, 3])
    }

    func test_a_station_without_a_category_plays_in_the_last_row() async throws {
        let appState = try await loadedAppState(favorites: [])

        XCTAssertEqual(appState.linkedStation(slug: "d")?.shelf?.id, .others)
    }

    /// A favorite the catalog dropped since the Top Shelf was saved.
    func test_a_station_the_catalog_no_longer_lists_opens_nothing() async throws {
        let appState = try await loadedAppState(favorites: ["gone"])

        XCTAssertNil(appState.linkedStation(slug: "gone"))
    }

    /// The whole way from the item's link to the station.
    func test_the_top_shelf_link_of_a_station_finds_it() async throws {
        let appState = try await loadedAppState(favorites: ["b"])
        let link = try XCTUnwrap(StationDeepLink.url(slug: "c"))

        let slug = try XCTUnwrap(StationDeepLink.slug(in: link))

        XCTAssertEqual(appState.linkedStation(slug: slug)?.station.slug, "c")
    }

    // MARK: - Helpers

    /// Stations a, b, c and d (ids 1 to 4): a and c filed under
    /// "General" (id 7), b under "Copii", d under none.
    private func loadedAppState(favorites: [String]) async throws -> AppState {
        let suite = "StationLinkRoutingTests.\(UUID().uuidString)"
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
        }
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defaults.set(favorites, forKey: "tv.favoriteSlugs")
        defaults.set(true, forKey: "tv.favoriteOrderKept")
        // "Pentru tine" puts a daily station first: a fixed order instead.
        defaults.set(StationSort.alphabetical.rawValue, forKey: "tv.sortOption")
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: defaults,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
        let general = StationGroup(
            id: 7, slug: "general", name: "General", order: 0,
            memberships: [.init(stationId: 1), .init(stationId: 3)]
        )
        // A category that holds every filed station has no row.
        let copii = StationGroup(
            id: 8, slug: "copii", name: "Copii", order: 1,
            memberships: [.init(stationId: 2)]
        )
        let catalog = ["a", "b", "c", "d"].enumerated().map {
            station($1, id: $0 + 1)
        }
        try StubAPIProtocol.serve(catalog, groups: [general, copii])
        await appState.loadStations()
        XCTAssertNil(appState.loadError)
        return appState
    }

    private func station(_ slug: String, id: Int) -> Station {
        Station(
            id: id,
            slug: slug,
            title: slug.capitalized,
            order: id,
            thumbnailUrl: nil,
            totalListeners: nil,
            stationStreams: [
                StationStream(order: 0, type: "MP3", streamUrl: "https://x/\(slug).mp3"),
            ],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: nil,
            reviewsStats: nil,
            stationType: nil,
            playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }
}
