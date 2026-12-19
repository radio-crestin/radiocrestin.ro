import XCTest
@testable import RadioCrestinTV

/// Settings' "Posturi afișate": hiding some stations, or showing only
/// some, takes them out of every list, previous / next and the Top Shelf,
/// keeps their favorite flag, and is kept on the device.
///
/// Like `AppStateListOrderTests`, these stay off `selectStation` and
/// `toggleFavorite`, which send PostHog events.
@MainActor
final class StationFilterTests: XCTestCase {

    // MARK: - The filter on its own

    func test_toate_shows_every_station() {
        let filter = StationFilter(mode: .all, hidden: ["s1"], only: ["s2"])
        XCTAssertEqual(filter.apply(catalog(1, 2, 3)).map(\.id), [1, 2, 3])
    }

    func test_ascunde_unele_leaves_out_the_hidden_ones() {
        let filter = StationFilter(mode: .hideSome, hidden: ["s2"])
        XCTAssertEqual(filter.apply(catalog(1, 2, 3)).map(\.id), [1, 3])
    }

    func test_doar_unele_keeps_only_the_chosen_ones() {
        let filter = StationFilter(mode: .onlySome, only: ["s3", "s1"])
        XCTAssertEqual(filter.apply(catalog(1, 2, 3)).map(\.id), [1, 3])
    }

    /// Nothing chosen yet: every station shows, and Settings says why.
    func test_an_empty_doar_unele_shows_every_station() {
        let filter = StationFilter(mode: .onlySome)
        XCTAssertEqual(filter.apply(catalog(1, 2)).map(\.id), [1, 2])
        XCTAssertTrue(filter.showsAllForLackOfChoice(among: catalog(1, 2)))
        XCTAssertEqual(filter.summary, "Toate")
    }

    /// Chosen stations the catalog no longer lists leave nothing to
    /// show: the app shows them all rather than an empty page.
    func test_a_choice_that_leaves_nothing_shows_every_station() {
        let gone = StationFilter(mode: .onlySome, only: ["gone"])
        XCTAssertEqual(gone.apply(catalog(1, 2)).map(\.id), [1, 2])

        let allHidden = StationFilter(mode: .hideSome, hidden: ["s1", "s2"])
        XCTAssertEqual(allHidden.apply(catalog(1, 2)).map(\.id), [1, 2])
    }

    /// Each mode keeps its own choice, so switching back finds it, and
    /// "Arată toate" empties only the current one.
    func test_each_mode_keeps_its_own_choice() {
        var filter = StationFilter(mode: .hideSome)
        filter.togglePicked("s1")
        filter.mode = .onlySome
        filter.togglePicked("s2")
        XCTAssertEqual(filter.picked, ["s2"])

        filter.mode = .hideSome
        XCTAssertEqual(filter.picked, ["s1"])
        filter.clearPicked()
        XCTAssertTrue(filter.hidden.isEmpty)
        XCTAssertEqual(filter.only, ["s2"])
    }

    func test_the_summary_counts_the_choice() {
        XCTAssertEqual(StationFilter().summary, "Toate")
        XCTAssertEqual(StationFilter(mode: .hideSome, hidden: ["a"]).summary, "1 ascuns")
        XCTAssertEqual(StationFilter(mode: .hideSome, hidden: ["a", "b"]).summary, "2 ascunse")
        XCTAssertEqual(StationFilter(mode: .onlySome, only: ["a", "b", "c"]).summary, "Doar 3")
    }

    // MARK: - In the app

    /// A hidden station leaves "Pentru tine", the category rows,
    /// "Favorite" and the grid; its favorite flag stays, so it comes back
    /// to "Favorite" when it is shown again.
    func test_a_hidden_station_leaves_every_row_and_keeps_its_favorite() async throws {
        let (appState, defaults) = try await loadedApp(favorites: ["s1", "s2"])

        appState.stationFilter = StationFilter(mode: .hideSome, hidden: ["s2"])

        XCTAssertFalse(rowsHold(2, in: appState))
        XCTAssertEqual(appState.displayedStations(in: .favorites).map(\.id), [1])
        XCTAssertTrue(appState.favorites.contains("s2"), "still a favorite")
        XCTAssertNotNil(defaults.data(forKey: StationFilterStore.key))

        appState.stationFilter.mode = .all

        XCTAssertTrue(rowsHold(2, in: appState))
        XCTAssertEqual(appState.displayedStations(in: .favorites).map(\.id), [1, 2])
    }

    func test_doar_unele_shows_only_the_chosen_stations() async throws {
        let (appState, _) = try await loadedApp()

        appState.stationFilter = StationFilter(mode: .onlySome, only: ["s1", "s3"])

        let shown = Set(appState.homeShelves.flatMap(\.stations).map(\.id))
        XCTAssertEqual(shown, [1, 3])
        XCTAssertEqual(Set(appState.forYouStations.map(\.id)), [1, 3])
    }

    /// Stepping skips hidden stations, also from a station that got hidden
    /// while it played: it goes on from where that station stood.
    func test_next_and_previous_skip_hidden_stations() async throws {
        let (appState, _) = try await loadedApp()
        appState.browse([1, 2, 3, 4])
        appState.stationFilter = StationFilter(mode: .hideSome, hidden: ["s2", "s3"])
        let byId = Dictionary(uniqueKeysWithValues: appState.stations.map { ($0.id, $0) })

        XCTAssertEqual(appState.nextStation(after: try XCTUnwrap(byId[1]))?.id, 4)
        XCTAssertEqual(appState.previousStation(before: try XCTUnwrap(byId[4]))?.id, 1)
        XCTAssertEqual(appState.nextStation(after: try XCTUnwrap(byId[2]))?.id, 4,
                       "the playing station, hidden, steps on from its place")
    }

    /// The choice is kept on the device: the next launch shows the same.
    func test_the_choice_is_kept_across_launches() async throws {
        let (appState, defaults) = try await loadedApp()
        appState.stationFilter = StationFilter(mode: .onlySome, only: ["s4"])

        let relaunched = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: defaults,
            catalogCache: StationCatalogCache(fileURL: nil)
        )

        XCTAssertEqual(relaunched.stationFilter, appState.stationFilter)
    }

    /// The Top Shelf leaves out a hidden favorite.
    func test_the_top_shelf_leaves_out_hidden_stations() async throws {
        let (appState, _) = try await loadedApp(favorites: ["s1", "s2"])
        let shelfSuite = "StationFilterTests.shelf.\(UUID().uuidString)"
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: shelfSuite) }
        let store = TopShelfStore(defaults: UserDefaults(suiteName: shelfSuite))
        let feed = TopShelfFeed(store: store) {}
        feed.follow(appState)

        appState.stationFilter = StationFilter(mode: .hideSome, hidden: ["s1"])

        let followed = await eventually { store.load().favorites.map(\.slug) == ["s2"] }
        XCTAssertTrue(followed)
    }

    // MARK: - Helpers

    /// An app with four stations loaded, on defaults of its own.
    private func loadedApp(
        favorites: [String] = []
    ) async throws -> (AppState, UserDefaults) {
        let suite = "StationFilterTests.\(UUID().uuidString)"
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
        }
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defaults.set(favorites, forKey: "tv.favoriteSlugs")
        defaults.set(true, forKey: "tv.favoriteOrderKept")
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: defaults,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
        try StubAPIProtocol.serve(catalog(1, 2, 3, 4))
        await appState.loadStations()
        XCTAssertNil(appState.loadError)
        return (appState, defaults)
    }

    private func rowsHold(_ id: Int, in appState: AppState) -> Bool {
        appState.homeShelves.contains { shelf in
            shelf.stations.contains { $0.id == id }
        }
    }

    private func catalog(_ ids: Int...) -> [Station] {
        ids.map { id in
            Station(
                id: id,
                slug: "s\(id)",
                title: "S\(id)",
                order: 0,
                thumbnailUrl: nil,
                totalListeners: 10 * id,
                stationStreams: [
                    StationStream(order: 0, type: "MP3", streamUrl: "https://x/s\(id).mp3"),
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
}
