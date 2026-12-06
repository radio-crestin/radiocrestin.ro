import XCTest
@testable import RadioCrestinTV

/// The grids keep the order they showed (E7) while station values update,
/// and previous / next without a browsing snapshot walk "Posturi" as shown.
///
/// `AppState` loads its catalog from a stubbed API. These tests stay off
/// `selectStation` and favourites: both send PostHog events, and the test
/// host app sets PostHog up with the production project.
@MainActor
final class AppStateListOrderTests: XCTestCase {

    private func station(
        _ id: Int,
        title: String? = nil,
        listeners: Int
    ) -> Station {
        Station(
            id: id,
            slug: "s\(id)",
            title: title ?? "S\(id)",
            order: 0,
            thumbnailUrl: nil,
            totalListeners: listeners,
            stationStreams: [
                StationStream(order: 0, type: "MP3",
                              streamUrl: "https://x/s\(id).mp3"),
            ],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: nil,
            reviewsStats: nil,
            stationType: nil,
            playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }

    /// An `AppState` on its own defaults and the stubbed API, sorted by
    /// listeners so the expected order is plain to read. It keeps no
    /// catalog between launches: every test starts from the network.
    private func makeAppState() -> AppState {
        let suite = "AppStateListOrderTests.\(UUID().uuidString)"
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
        }
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: UserDefaults(suiteName: suite) ?? .standard,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
        appState.sortOption = .listeners
        return appState
    }

    /// Serves `catalog` and runs a full refresh, as a launch or a return
    /// to the app does.
    private func load(
        _ catalog: [Station],
        into appState: AppState
    ) async throws {
        try StubAPIProtocol.serve(catalog)
        await appState.loadStations()
        XCTAssertNil(appState.loadError)
    }

    private func shownIds(_ appState: AppState) -> [Int] {
        appState.displayedStations(in: .all).map(\.id)
    }

    // MARK: - Moving a favorite ("Mută")

    /// The row shows the favorites in their new order at once, the save
    /// keeps it, and a move given up puts them back. The favorites come
    /// from a save: toggling one would send a PostHog event.
    func test_moving_a_favorite_reorders_its_row_and_is_saved() async throws {
        let suite = "AppStateListOrderTests.\(UUID().uuidString)"
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
        }
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defaults.set(["s1", "s2", "s3"], forKey: "tv.favoriteSlugs")
        defaults.set(true, forKey: "tv.favoriteOrderKept")
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: defaults,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
        let third = station(3, listeners: 1)
        try await load(
            [station(1, listeners: 3), station(2, listeners: 2), third],
            into: appState
        )
        func favoriteIds() -> [Int] {
            appState.displayedStations(in: .favorites).map(\.id)
        }
        XCTAssertEqual(favoriteIds(), [1, 2, 3])

        XCTAssertTrue(appState.moveFavorite(third, by: -1))
        XCTAssertEqual(favoriteIds(), [1, 3, 2])
        XCTAssertTrue(appState.moveFavoriteFirst(third))
        XCTAssertEqual(favoriteIds(), [3, 1, 2])
        XCTAssertFalse(appState.moveFavorite(third, by: -1), "at the start")
        XCTAssertEqual(
            defaults.stringArray(forKey: "tv.favoriteSlugs"),
            ["s3", "s1", "s2"]
        )

        appState.restoreFavoriteOrder(["s1", "s2", "s3"])
        XCTAssertEqual(favoriteIds(), [1, 2, 3])
    }

    // MARK: - Stable order (E7)

    func test_the_grid_keeps_its_order_when_listener_counts_change() async throws {
        let appState = makeAppState()
        try await load(
            [station(1, listeners: 30), station(2, listeners: 20),
             station(3, listeners: 10)],
            into: appState
        )
        XCTAssertEqual(shownIds(appState), [1, 2, 3])

        try await load(
            [station(1, listeners: 30), station(2, listeners: 20),
             station(3, listeners: 99)],
            into: appState
        )

        XCTAssertEqual(shownIds(appState), [1, 2, 3])
        XCTAssertEqual(
            appState.displayedStations(in: .all).last?.totalListeners, 99
        )
        XCTAssertEqual(appState.sortedStations.map(\.id), [3, 1, 2])
    }

    func test_new_stations_join_at_the_end_and_removed_ones_leave() async throws {
        let appState = makeAppState()
        try await load(
            [station(1, listeners: 30), station(2, listeners: 20),
             station(3, listeners: 10)],
            into: appState
        )

        try await load(
            [station(1, listeners: 30), station(3, listeners: 10),
             station(4, listeners: 50)],
            into: appState
        )

        XCTAssertEqual(shownIds(appState), [1, 3, 4])
    }

    func test_switching_to_the_tab_ranks_it_again() async throws {
        let appState = makeAppState()
        try await load(
            [station(1, listeners: 30), station(2, listeners: 20),
             station(3, listeners: 10)],
            into: appState
        )
        try await load(
            [station(1, listeners: 30), station(2, listeners: 20),
             station(3, listeners: 99)],
            into: appState
        )

        appState.refreshOrder(of: .all)

        XCTAssertEqual(shownIds(appState), [3, 1, 2])
    }

    func test_changing_the_sort_ranks_the_grid_again() async throws {
        let appState = makeAppState()
        try await load(
            [station(1, title: "Zorii", listeners: 30),
             station(2, title: "Bucuria", listeners: 20),
             station(3, title: "Alfa", listeners: 10)],
            into: appState
        )
        XCTAssertEqual(shownIds(appState), [1, 2, 3])

        appState.sortOption = .alphabetical

        XCTAssertEqual(shownIds(appState), [3, 2, 1])
    }

    // MARK: - "Pentru tine"

    private func forYouRow(_ appState: AppState) throws -> StationShelf {
        try XCTUnwrap(appState.homeShelves.first { $0.id == .forYou })
    }

    /// The row is the phone's "Pentru tine" whatever the sort chosen
    /// (here by listeners), second, after "Favorite".
    func test_pentru_tine_is_the_recommended_order_after_favorite() async throws {
        let appState = makeAppState()
        let catalog = (1...8).map { station($0, listeners: $0 * 10) }
        try await load(catalog, into: appState)

        let shelves = appState.homeShelves
        let recommended = StationSortService.sort(
            appState.stations, by: .recommended,
            playCounts: [:], favoriteSlugs: []
        )

        XCTAssertEqual(shelves.prefix(2).map(\.id), [.favorites, .forYou])
        XCTAssertEqual(
            try forYouRow(appState).stations.map(\.id),
            recommended.map(\.id)
        )
        XCTAssertEqual(shownIds(appState), [8, 7, 6, 5, 4, 3, 2, 1])
    }

    /// Like the other rows it keeps the order it showed while the numbers
    /// behind it change.
    func test_pentru_tine_keeps_its_order_when_listener_counts_change() async throws {
        let appState = makeAppState()
        try await load((1...8).map { station($0, listeners: $0 * 10) },
                       into: appState)
        let shown = try forYouRow(appState).stations.map(\.id)

        try await load((1...8).map { station($0, listeners: 100 - $0 * 10) },
                       into: appState)

        XCTAssertEqual(try forYouRow(appState).stations.map(\.id), shown)
    }

    /// A card pressed in the row: previous / next walk the row as shown.
    func test_next_and_previous_walk_pentru_tine_when_opened_from_it() async throws {
        let appState = makeAppState()
        try await load((1...8).map { station($0, listeners: $0 * 10) },
                       into: appState)
        let row = try forYouRow(appState).stations
        appState.browse(row.map(\.id))

        XCTAssertEqual(appState.nextStation(after: row[0])?.id, row[1].id)
        XCTAssertEqual(appState.nextStation(after: row[6])?.id, row[7].id)
        XCTAssertEqual(appState.nextStation(after: row[7])?.id, row[0].id)
        XCTAssertEqual(appState.previousStation(before: row[0])?.id, row[7].id)
    }

    // MARK: - Previous / next without a browsing snapshot

    /// Four stations, so the order shown and the live ranking are not just
    /// rotations of each other (which would have the same neighbours).
    func test_next_and_previous_walk_posturi_as_shown_and_wrap() async throws {
        let appState = makeAppState()
        try await load(
            [station(1, listeners: 40), station(2, listeners: 30),
             station(3, listeners: 20), station(4, listeners: 10)],
            into: appState
        )
        // Ranked live, 2 would now come after 3.
        try await load(
            [station(1, listeners: 40), station(2, listeners: 15),
             station(3, listeners: 20), station(4, listeners: 10)],
            into: appState
        )
        XCTAssertEqual(shownIds(appState), [1, 2, 3, 4])
        XCTAssertEqual(appState.sortedStations.map(\.id), [1, 3, 2, 4])

        let byId = Dictionary(
            uniqueKeysWithValues: appState.stations.map { ($0.id, $0) }
        )
        let first = try XCTUnwrap(byId[1])
        let third = try XCTUnwrap(byId[3])
        let last = try XCTUnwrap(byId[4])

        XCTAssertEqual(appState.nextStation(after: first)?.id, 2)
        XCTAssertEqual(appState.previousStation(before: third)?.id, 2)
        XCTAssertEqual(appState.nextStation(after: last)?.id, 1)
        XCTAssertEqual(appState.previousStation(before: first)?.id, 4)
    }
}
