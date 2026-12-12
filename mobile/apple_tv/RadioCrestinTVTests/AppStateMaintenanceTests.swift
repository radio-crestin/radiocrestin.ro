import XCTest
@testable import RadioCrestinTV

/// The API under maintenance: the app keeps the stations it saved, shows
/// the API's notice, hides what needs the API, leaves HLS out, and brings
/// it all back with the first normal answer.
///
/// Like `AppStateLaunchTests`, these stay off the paths that send PostHog
/// events (an ordinary failed load): the test host app sets PostHog up
/// with the production project. The maintenance answer itself sends none.
@MainActor
final class AppStateMaintenanceTests: XCTestCase {

    private var suite = ""
    private var defaults = UserDefaults.standard
    private var cache = StationCatalogCache(fileURL: nil)
    private var bundledURL: URL?
    private var appStates: [AppState] = []

    override func setUp() async throws {
        suite = "AppStateMaintenanceTests.\(UUID().uuidString)"
        defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        let folder = FileManager.default.temporaryDirectory
        bundledURL = folder.appendingPathComponent("\(suite).bundled.json")
        cache = StationCatalogCache(
            fileURL: folder.appendingPathComponent("\(suite).json"),
            bundledFileURL: bundledURL
        )
    }

    override func tearDown() async throws {
        appStates.forEach { $0.stopPeriodicLoop() }
        appStates = []
        defaults.removePersistentDomain(forName: suite)
        for url in [cache.fileURL, bundledURL].compactMap({ $0 }) {
            try? FileManager.default.removeItem(at: url)
        }
        StubAPIProtocol.reset()
    }

    /// A launch on this test's defaults and saved catalog.
    private func launch() -> AppState {
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: defaults,
            catalogCache: cache,
            reportListening: { _, _ in }
        )
        appStates.append(appState)
        return appState
    }

    private func station(_ id: Int, listeners: Int = 10) -> Station {
        Station(
            id: id,
            slug: "s\(id)",
            title: "S\(id)",
            order: id,
            thumbnailUrl: nil,
            totalListeners: listeners,
            stationStreams: [
                StationStream(order: 0, type: "HLS",
                              streamUrl: "https://hls.radiocrestin.ro/hls/s\(id)/index.m3u8"),
                StationStream(order: 1, type: "direct_stream",
                              streamUrl: "https://radio.example/s\(id).mp3"),
            ],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: nil,
            reviewsStats: ReviewsStats(averageRating: 4.5, numberOfReviews: 20),
            stationType: nil,
            playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }

    /// A launch with `catalog` saved by the last one, while the API is
    /// under maintenance.
    private func launchUnderMaintenance(
        saved catalog: [Station]
    ) async -> AppState {
        await cache.save(StationCatalog(stations: catalog))
        StubAPIProtocol.serveMaintenance()
        let appState = launch()
        await appState.loadStations()
        return appState
    }

    private func requested(_ path: String) -> Bool {
        StubAPIProtocol.requestedURLs.contains { $0.path == path }
    }

    // MARK: - Entering

    func test_the_saved_stations_stay_and_the_notice_shows() async {
        let appState = await launchUnderMaintenance(saved: [station(1), station(2)])

        XCTAssertNotNil(appState.maintenance)
        XCTAssertEqual(appState.stations.map(\.id), [1, 2])
        XCTAssertFalse(appState.homeShelves.isEmpty)
    }

    func test_the_screens_get_no_live_data_but_the_ranking_keeps_it() async {
        let appState = await launchUnderMaintenance(saved: [station(1), station(2)])

        let shown = appState.displayedStations(in: .all)
        XCTAssertEqual(shown.map(\.id).sorted(), [1, 2])
        XCTAssertTrue(shown.allSatisfy {
            $0.totalListeners == nil && $0.reviewsStats == nil
                && $0.uptime == nil && $0.nowPlaying == nil
        })
        XCTAssertTrue(appState.homeShelves.flatMap(\.stations).allSatisfy {
            $0.totalListeners == nil
        })
        XCTAssertEqual(appState.stations.map(\.totalListeners), [10, 10])
    }

    /// Nothing is listed, so nothing plays: the API's own words, that the
    /// stations will be back, are true there.
    func test_without_a_saved_catalog_the_notice_is_the_error_shown() async {
        StubAPIProtocol.serveMaintenance()
        let appState = launch()

        await appState.loadStations()

        XCTAssertTrue(appState.stations.isEmpty)
        XCTAssertEqual(appState.loadError, MaintenanceNotice.defaultText)
        XCTAssertNotNil(appState.maintenance)
    }

    func test_the_station_picked_shows_without_live_data() async {
        let appState = await launchUnderMaintenance(saved: [station(1), station(2)])
        let card = appState.displayedStations(in: .all)[0]

        appState.selectStation(card)

        XCTAssertEqual(appState.currentStation?.id, card.id)
        XCTAssertNil(appState.currentStation?.totalListeners)
        XCTAssertNil(appState.currentStation?.reviewsStats)
        XCTAssertNotNil(
            appState.stations.first { $0.id == card.id }?.reviewsStats,
            "the list keeps the station's own data"
        )
    }

    func test_no_song_history_is_asked_for() async {
        let appState = await launchUnderMaintenance(saved: [station(1), station(2)])

        appState.selectStation(appState.stations[0], browsingOrder: [1, 2])
        await letQueuedWorkRun()

        XCTAssertFalse(requested("/api/v1/stations-metadata-history"))
    }

    func test_the_check_runs_once_a_minute_even_on_a_direct_stream() {
        XCTAssertTrue(AppState.isPeriodicSyncDue(afterWakes: 1, playingDirectStream: true))
        XCTAssertFalse(AppState.isPeriodicSyncDue(
            afterWakes: 1, playingDirectStream: true, underMaintenance: true
        ))
        XCTAssertFalse(AppState.isPeriodicSyncDue(
            afterWakes: 3, playingDirectStream: true, underMaintenance: true
        ))
        XCTAssertTrue(AppState.isPeriodicSyncDue(
            afterWakes: 4, playingDirectStream: true, underMaintenance: true
        ))
    }

    // MARK: - The catalog the app ships

    /// Ships `stations` with the app, as `bundled-catalog.json` would.
    private func ship(_ stations: [Station]) throws {
        let data = try JSONEncoder().encode(StationCatalog(stations: stations))
        try data.write(to: try XCTUnwrap(bundledURL))
    }

    func test_with_nothing_saved_the_shipped_catalog_shows() async throws {
        try ship([station(7), station(8)])
        StubAPIProtocol.serveMaintenance()
        let appState = launch()
        XCTAssertTrue(appState.stations.isEmpty, "the API is asked first")

        await appState.loadStations()

        XCTAssertEqual(appState.stations.map(\.id), [7, 8])
        XCTAssertNotNil(appState.maintenance)
        XCTAssertTrue(appState.stations.allSatisfy { $0.totalListeners == nil })
        XCTAssertNil(cache.load(), "never saved over the cache")
    }

    func test_a_saved_catalog_wins_over_the_shipped_one() async throws {
        try ship([station(7)])

        let appState = await launchUnderMaintenance(saved: [station(1), station(2)])

        XCTAssertEqual(appState.stations.map(\.id), [1, 2])
    }

    func test_the_api_wins_over_the_shipped_catalog() async throws {
        try ship([station(7)])
        try StubAPIProtocol.serve([station(1)])
        let appState = launch()

        await appState.loadStations()

        XCTAssertEqual(appState.stations.map(\.id), [1])
    }

    func test_the_api_replaces_the_shipped_catalog_once_it_answers() async throws {
        try ship([station(7), station(8)])
        StubAPIProtocol.serveMaintenance()
        let appState = launch()
        await appState.loadStations()

        StubAPIProtocol.serveMaintenance(false)
        try StubAPIProtocol.serve([station(1), station(7)])
        await appState.loadStations()

        XCTAssertEqual(appState.stations.map(\.id), [1, 7])
        XCTAssertEqual(cache.load()?.stations.map(\.id), [1, 7])
        XCTAssertEqual(
            appState.displayedStations(in: .all).first { $0.id == 1 }?.totalListeners, 10,
            "the rows rank the API's catalog"
        )
    }

    // MARK: - Leaving

    func test_the_first_normal_answer_ends_it_and_brings_the_data_back() async throws {
        let appState = await launchUnderMaintenance(saved: [station(1), station(2)])
        appState.selectStation(appState.stations[0], browsingOrder: [1, 2])
        XCTAssertNil(appState.currentStation?.totalListeners)

        StubAPIProtocol.serveMaintenance(false)
        try StubAPIProtocol.serve([station(1, listeners: 42), station(2)])
        await appState.loadStations()

        XCTAssertNil(appState.maintenance)
        XCTAssertNil(appState.loadError)
        XCTAssertEqual(appState.currentStation?.totalListeners, 42)
        XCTAssertEqual(
            appState.displayedStations(in: .all).first { $0.id == 1 }?.totalListeners, 42
        )
    }

    func test_the_song_history_comes_once_it_ends() async throws {
        let appState = await launchUnderMaintenance(saved: [station(1), station(2)])
        appState.selectStation(appState.stations[0], browsingOrder: [1, 2])
        await letQueuedWorkRun()

        StubAPIProtocol.serveMaintenance(false)
        try StubAPIProtocol.serve([station(1), station(2)])
        await appState.loadStations()

        let asked = await eventually { self.requested("/api/v1/stations-metadata-history") }
        XCTAssertTrue(asked)
    }

    // MARK: - Ordinary failures
    //
    // Met by the audio's fetch, which sends its failures nowhere: no
    // station is picked, so no full refresh (which reports them) runs.

    private func launchAnswered() async throws -> AppState {
        try StubAPIProtocol.serve([station(1)])
        let appState = launch()
        await appState.loadStations()
        XCTAssertNil(appState.maintenance)
        return appState
    }

    func test_an_unreachable_api_is_no_maintenance() async throws {
        let appState = try await launchAnswered()
        StubAPIProtocol.setUnreachable("/api/v1/stations-metadata")

        await appState.refreshMetadataNow()

        XCTAssertNil(appState.maintenance)
        XCTAssertEqual(appState.displayedStations(in: .all).first?.totalListeners, 10)
    }

    func test_a_server_fault_is_no_maintenance() async throws {
        let appState = try await launchAnswered()
        StubAPIProtocol.answerEverything(with: .init(
            status: 503, body: Data("Service Unavailable".utf8)
        ))

        await appState.refreshMetadataNow()

        XCTAssertNil(appState.maintenance)
    }

    func test_any_fetch_that_meets_the_notice_starts_it() async throws {
        let appState = try await launchAnswered()
        StubAPIProtocol.serveMaintenance()

        await appState.refreshMetadataNow()

        XCTAssertNotNil(appState.maintenance)
        XCTAssertNil(appState.displayedStations(in: .all).first?.totalListeners)
    }

    // MARK: - The player

    func test_the_player_leaves_hls_out_while_it_lasts() async throws {
        let appState = await launchUnderMaintenance(saved: [station(1)])
        let playback = PlaybackCoordinator()
        playback.start(appState: appState, songRatings: SongRatings(defaults: defaults))
        addTeardownBlock { playback.player.stop() }

        XCTAssertTrue(playback.player.skipsHls)

        StubAPIProtocol.serveMaintenance(false)
        try StubAPIProtocol.serve([station(1)])
        await appState.loadStations()

        XCTAssertFalse(playback.player.skipsHls)
    }
}
