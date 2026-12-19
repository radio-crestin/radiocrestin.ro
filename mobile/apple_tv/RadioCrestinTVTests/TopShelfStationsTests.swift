import XCTest
@testable import RadioCrestinTV

/// What the Top Shelf lists: the favorites first, in the listener's
/// order, then the stations played lately that are not favorites; and how
/// the app hands it to the extension through the App Group.
@MainActor
final class TopShelfStationsTests: XCTestCase {

    // MARK: - Building the shelf

    func test_the_favorites_come_first_in_their_order_then_the_recent_ones() {
        let shelf = TopShelfStations(
            favorites: ["c", "a"],
            recents: ["b", "a", "d"],
            among: catalog("a", "b", "c", "d")
        )

        XCTAssertEqual(shelf.favorites.map(\.slug), ["c", "a"])
        XCTAssertEqual(shelf.recents.map(\.slug), ["b", "d"], "a is a favorite")
    }

    /// A station the catalog no longer lists has nothing to show.
    func test_stations_the_catalog_does_not_list_are_left_out() {
        let shelf = TopShelfStations(
            favorites: ["gone", "a"], recents: ["gone"], among: catalog("a")
        )

        XCTAssertEqual(shelf.favorites.map(\.slug), ["a"])
        XCTAssertTrue(shelf.recents.isEmpty)
    }

    func test_only_the_last_few_stations_played_are_listed() {
        let slugs = (1...15).map { "s\($0)" }
        let shelf = TopShelfStations(
            favorites: [], recents: slugs, among: catalog(slugs)
        )

        XCTAssertEqual(
            shelf.recents.map(\.slug),
            Array(slugs.prefix(TopShelfStations.maxRecents))
        )
    }

    /// The song changes every few minutes; the logo stays.
    func test_an_item_shows_the_stations_name_and_logo_not_the_songs_picture() {
        var station = station("a", id: 1)
        station.nowPlaying = NowPlaying(
            id: 1, timestamp: nil,
            song: Song(id: 1, name: "Cântec", thumbnailUrl: "https://x/song.jpg", artist: nil)
        )

        let item = TopShelfStation(station)

        XCTAssertEqual(item.title, "A")
        XCTAssertEqual(item.logoURL, URL(string: "https://x/a.png"))
    }

    // MARK: - The App Group

    func test_the_shelf_saved_is_the_shelf_loaded() {
        let store = TopShelfStore(defaults: defaults())
        let shelf = TopShelfStations(
            favorites: [TopShelfStation(slug: "a", title: "A", logoURL: URL(string: "https://x/a.png"))],
            recents: [TopShelfStation(slug: "b", title: "B", logoURL: nil)]
        )

        XCTAssertTrue(store.save(shelf))

        XCTAssertEqual(store.load(), shelf)
    }

    func test_nothing_saved_is_an_empty_shelf() {
        XCTAssertTrue(TopShelfStore(defaults: defaults()).load().isEmpty)
    }

    /// Without the App Group nothing is kept, and nothing breaks.
    func test_without_the_app_group_nothing_is_saved() {
        let store = TopShelfStore(defaults: nil)

        XCTAssertFalse(store.save(TopShelfStations(favorites: [item("a")])))
        XCTAssertTrue(store.load().isEmpty)
    }

    /// The system asks the extension again only when the shelf changed.
    func test_the_system_is_told_only_when_the_shelf_changes() {
        var reloads = 0
        let feed = TopShelfFeed(store: TopShelfStore(defaults: defaults())) {
            reloads += 1
        }
        let shelf = TopShelfStations(favorites: [item("a")])

        feed.publish(shelf)
        feed.publish(shelf)
        XCTAssertEqual(reloads, 1)

        feed.publish(TopShelfStations(favorites: [item("a"), item("b")]))
        XCTAssertEqual(reloads, 2)
    }

    /// The app keeps the shelf in step with its favorites from the first
    /// catalog on; a metadata refresh, which changes no name nor logo,
    /// does not reload it.
    func test_the_feed_follows_the_favorites() async throws {
        let suite = "TopShelfStationsTests.app.\(UUID().uuidString)"
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
        }
        let appDefaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        appDefaults.set(["b"], forKey: "tv.favoriteSlugs")
        appDefaults.set(true, forKey: "tv.favoriteOrderKept")
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: appDefaults,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
        let store = TopShelfStore(defaults: defaults())
        var reloads = 0
        let feed = TopShelfFeed(store: store) { reloads += 1 }
        feed.follow(appState)
        XCTAssertEqual(reloads, 0, "no catalog yet")

        try StubAPIProtocol.serve(catalog("a", "b"))
        await appState.loadStations()
        let followed = await eventually { reloads == 1 }
        XCTAssertTrue(followed)
        XCTAssertEqual(store.load().favorites.map(\.slug), ["b"])

        await appState.loadStations()
        await letQueuedWorkRun()
        XCTAssertEqual(reloads, 1)
    }

    // MARK: - Helpers

    /// Defaults of their own, standing in for the App Group's.
    private func defaults() -> UserDefaults {
        let suite = "TopShelfStationsTests.\(UUID().uuidString)"
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: suite) }
        return UserDefaults(suiteName: suite) ?? .standard
    }

    private func item(_ slug: String) -> TopShelfStation {
        TopShelfStation(slug: slug, title: slug.capitalized, logoURL: nil)
    }

    private func catalog(_ slugs: String...) -> [Station] {
        catalog(slugs)
    }

    private func catalog(_ slugs: [String]) -> [Station] {
        slugs.enumerated().map { station($1, id: $0 + 1) }
    }

    private func station(_ slug: String, id: Int) -> Station {
        Station(
            id: id,
            slug: slug,
            title: slug.capitalized,
            order: 0,
            thumbnailUrl: "https://x/\(slug).png",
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
