import XCTest
@testable import RadioCrestinTV

/// Settings' "Aranjare" and "Categorii": which rows the home screen shows
/// and whether they are grids, after the station filter, kept on the
/// device; previous / next and the Top Shelf follow them.
@MainActor
final class HomeDisplayTests: XCTestCase {

    // MARK: - On its own

    private let shelves = [
        StationShelf(id: .favorites, title: "Favorite", stations: []),
        StationShelf(id: .forYou, title: "Pentru tine", stations: [HomeDisplayTests.station(1), HomeDisplayTests.station(2)]),
        StationShelf(id: .group(7), title: "Copii", stations: [HomeDisplayTests.station(1)], groupSlug: "copii"),
        StationShelf(id: .others, title: "Alte posturi", stations: [HomeDisplayTests.station(2)]),
    ]

    func test_the_defaults_leave_the_rows_as_they_are() {
        XCTAssertEqual(HomeDisplay().arrange(shelves), shelves)
    }

    func test_only_pentru_tine_or_only_favorite() {
        let forYou = HomeDisplay(categories: .forYouOnly).arrange(shelves)
        XCTAssertEqual(forYou.map(\.id), [.forYou])

        let favorites = HomeDisplay(categories: .favoritesOnly)
        XCTAssertEqual(favorites.arrange(shelves).map(\.id), [.favorites])
        XCTAssertTrue(favorites.showsNoFavorites(in: favorites.arrange(shelves)),
                      "no favorite yet: the screen says how to add one")
    }

    func test_hidden_categories_leave_by_their_slug() {
        let display = HomeDisplay(categories: .hideSome, hiddenCategories: ["group-copii", "for-you"])
        XCTAssertEqual(display.arrange(shelves).map(\.id), [.favorites, .others])
        XCTAssertEqual(display.categoriesSummary, "2 ascunse")
        XCTAssertTrue(display.showsFavorites)
    }

    func test_hiding_every_category_shows_them_all() {
        let all = Set(shelves.map(\.categoryKey))
        let display = HomeDisplay(categories: .hideSome, hiddenCategories: all)
        XCTAssertEqual(display.arrange(shelves).map(\.id), shelves.map(\.id))
    }

    /// Every category in whole lines; "Favorite" stays a row, where a
    /// favorite moves sideways.
    func test_the_grid_layout_makes_every_category_a_grid_but_favorite() {
        let arranged = HomeDisplay(layout: .grid).arrange(shelves)
        XCTAssertEqual(arranged.map(\.isGrid), [false, true, true, true])

        let lines = HomeShelves.lines(of: arranged, perLine: 1)
        XCTAssertEqual(lines.filter { $0.shelf.id == .forYou }.count, 2)
        XCTAssertEqual(lines.filter { $0.shelf.id == .forYou }.map(\.isFirst), [true, false],
                       "the title shows over the first line only")
    }

    // MARK: - In the app

    /// Previous / next walk the whole home screen, "Favorite" first, each
    /// station once: from the last favorite on to "Pentru tine", not back
    /// to the first favorite.
    func test_previous_next_walk_the_home_screen_from_the_favorites_on() async throws {
        let (appState, _) = try await loadedApp(favorites: ["s3", "s1"])
        let order = appState.homeOrder
        XCTAssertEqual(Array(order.prefix(2)), [3, 1])
        XCTAssertEqual(Set(order), [1, 2, 3, 4])
        XCTAssertEqual(order.count, 4, "each station once")

        appState.browse(order)
        let byId = Dictionary(uniqueKeysWithValues: appState.stations.map { ($0.id, $0) })
        var walked = [3]
        for _ in 0..<4 {
            let current = try XCTUnwrap(byId[walked.last!])
            walked.append(try XCTUnwrap(appState.nextStation(after: current)).id)
        }
        XCTAssertEqual(walked, order + [3])
        XCTAssertEqual(appState.previousStation(before: try XCTUnwrap(byId[3]))?.id, order.last)
    }

    func test_previous_next_keep_to_the_categories_shown() async throws {
        let (appState, defaults) = try await loadedApp(favorites: ["s1", "s3"])
        appState.homeDisplay = HomeDisplay(categories: .favoritesOnly)

        XCTAssertEqual(appState.homeShelves.flatMap(\.stations).map(\.id), [1, 3])
        let first = try XCTUnwrap(appState.stations.first { $0.id == 1 })
        XCTAssertEqual(appState.nextStation(after: first)?.id, 3)

        let relaunched = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: defaults,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
        XCTAssertEqual(relaunched.homeDisplay, appState.homeDisplay, "kept on the device")
    }

    /// The station filter applies first: a hidden station is in no
    /// category, "Pentru tine" included.
    func test_the_station_filter_applies_before_the_categories() async throws {
        let (appState, _) = try await loadedApp()
        appState.stationFilter = StationFilter(mode: .hideSome, hidden: ["s2"])
        appState.homeDisplay = HomeDisplay(layout: .grid, categories: .forYouOnly)

        let shelves = appState.homeShelves
        XCTAssertEqual(shelves.map(\.id), [.forYou])
        XCTAssertEqual(Set(shelves[0].stations.map(\.id)), [1, 3, 4])
        XCTAssertTrue(shelves[0].isGrid)
    }

    func test_the_top_shelf_leaves_out_favorites_the_home_screen_hides() async throws {
        let (appState, _) = try await loadedApp(favorites: ["s1"])
        let shelfSuite = "HomeDisplayTests.shelf.\(UUID().uuidString)"
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: shelfSuite) }
        let store = TopShelfStore(defaults: UserDefaults(suiteName: shelfSuite))
        let feed = TopShelfFeed(store: store) {}
        feed.follow(appState)
        let listed = await eventually { store.load().favorites.map(\.slug) == ["s1"] }
        XCTAssertTrue(listed)

        appState.homeDisplay = HomeDisplay(categories: .forYouOnly)

        let left = await eventually { store.load().favorites.isEmpty }
        XCTAssertTrue(left)
    }

    // MARK: - Helpers

    private func loadedApp(
        favorites: [String] = []
    ) async throws -> (AppState, UserDefaults) {
        let suite = "HomeDisplayTests.\(UUID().uuidString)"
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
        try StubAPIProtocol.serve((1...4).map(Self.station))
        await appState.loadStations()
        XCTAssertNil(appState.loadError)
        return (appState, defaults)
    }

    private static func station(_ id: Int) -> Station {
        Station(
            id: id, slug: "s\(id)", title: "S\(id)", order: 0,
            thumbnailUrl: nil, totalListeners: 10 * id,
            stationStreams: [
                StationStream(order: 0, type: "MP3", streamUrl: "https://x/s\(id).mp3"),
            ],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: nil, reviewsStats: nil, stationType: nil,
            playlistItems: nil, hlsDvrStreamUrl: nil
        )
    }
}
