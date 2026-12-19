import XCTest
@testable import RadioCrestinTV

/// A playlist station's items are fetched again at the cadence the backend
/// sets (`playlist_refresh_seconds`), or every 5 s while its page is open
/// without one, and the fetched list replaces the station's own: its page
/// lists new clips without the playing item being touched.
@MainActor
final class PlaylistRefreshTests: XCTestCase {

    override func tearDown() async throws {
        StubAPIProtocol.reset()
    }

    private func clip(_ id: Int) -> PlaylistItem {
        PlaylistItem(
            id: id, order: id, type: "youtube",
            url: "https://www.youtube.com/watch?v=clip\(id)",
            title: "Clip \(id)", thumbnailUrl: nil, durationSeconds: nil
        )
    }

    private func station(
        id: Int = 7,
        type: String? = "playlist",
        items: [PlaylistItem]? = nil,
        refreshSeconds: Int? = nil
    ) -> Station {
        Station(
            id: id, slug: "clips-\(id)", title: "Clips", order: 0,
            thumbnailUrl: nil, totalListeners: nil, stationStreams: [],
            uptime: nil, nowPlaying: nil, reviewsStats: nil,
            stationType: type, playlistItems: items ?? [clip(1)],
            hlsDvrStreamUrl: nil, playlistRefreshSeconds: refreshSeconds
        )
    }

    private func makePlayer() -> AudioPlayer {
        AudioPlayer(
            repository: StubAPIProtocol.repository(),
            reportError: { _, _, _ in }
        )
    }

    // MARK: - The cadence

    func test_without_a_setting_it_refreshes_every_5_s_only_while_the_page_shows() {
        let playlist = station()
        XCTAssertNil(PlaylistRefresh.interval(for: playlist, pageIsOpen: false))
        XCTAssertEqual(PlaylistRefresh.interval(for: playlist, pageIsOpen: true), 5)
    }

    func test_the_backend_setting_holds_with_the_page_closed_too() {
        let playlist = station(refreshSeconds: 60)
        XCTAssertEqual(PlaylistRefresh.interval(for: playlist, pageIsOpen: false), 60)
        XCTAssertEqual(PlaylistRefresh.interval(for: playlist, pageIsOpen: true), 60)
    }

    func test_a_setting_under_5_s_refreshes_every_5_s() {
        XCTAssertEqual(
            PlaylistRefresh.interval(for: station(refreshSeconds: 2), pageIsOpen: false), 5
        )
    }

    func test_a_radio_never_refreshes_a_playlist() {
        let radio = station(type: "radio", refreshSeconds: 60)
        XCTAssertNil(PlaylistRefresh.interval(for: radio, pageIsOpen: true))
        XCTAssertNil(PlaylistRefresh.interval(for: nil, pageIsOpen: true))
    }

    func test_the_setting_decodes_and_older_payloads_without_it_still_do() throws {
        let with = try JSONDecoder().decode(Station.self, from: Data("""
        {"id": 1, "slug": "a", "title": "A", "order": 0, "station_streams": [],
         "station_type": "playlist", "playlist_refresh_seconds": 60}
        """.utf8))
        let without = try JSONDecoder().decode(Station.self, from: Data("""
        {"id": 2, "slug": "b", "title": "B", "order": 0, "station_streams": []}
        """.utf8))
        XCTAssertEqual(with.playlistRefreshSeconds, 60)
        XCTAssertNil(without.playlistRefreshSeconds)
    }

    // MARK: - The engine's sync

    func test_the_engine_syncs_while_the_page_shows_or_the_station_sets_a_refresh() {
        let player = makePlayer()

        player.play(station())
        XCTAssertNil(player.playlistSyncInterval)
        player.playlistPageOpened()
        XCTAssertEqual(player.playlistSyncInterval, 5)
        player.playlistPageClosed()
        XCTAssertNil(player.playlistSyncInterval)

        player.play(station(id: 8, refreshSeconds: 60))
        XCTAssertEqual(player.playlistSyncInterval, 60)
        player.stop()
        XCTAssertNil(player.playlistSyncInterval)
    }

    func test_a_fetched_list_reaches_the_station_with_its_clips() async throws {
        let clips = [clip(3), clip(2), clip(1)]
        try StubAPIProtocol.servePlaylist(clips, id: 7, slug: "clips-7")
        let player = makePlayer()
        var fetched: [PlaylistItem]?
        player.onPlaylistFetched = { id, items in
            if id == 7 { fetched = items }
        }

        player.play(station(refreshSeconds: 60))

        let arrived = await eventually { fetched != nil }
        XCTAssertTrue(arrived)
        XCTAssertEqual(fetched, clips)
        player.stop()
    }

    // MARK: - The list on screen

    private func appStateShowing(_ stations: [Station]) async throws -> AppState {
        let suite = "PlaylistRefreshTests.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        addTeardownBlock { defaults.removePersistentDomain(forName: suite) }
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: defaults,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
        try StubAPIProtocol.serve(stations)
        await appState.loadStations()
        return appState
    }

    func test_a_fetched_list_replaces_the_stations_and_outlasts_an_older_catalog() async throws {
        let old = station(items: [clip(1)], refreshSeconds: 60)
        let appState = try await appStateShowing([old])

        appState.playlistFetched([clip(2), clip(1)], forStationId: old.id)
        XCTAssertEqual(appState.stations.first?.playlistItems, [clip(2), clip(1)])

        // The catalog, cached for up to a minute, still lists the old one.
        await appState.loadStations()
        XCTAssertEqual(appState.stations.first?.playlistItems, [clip(2), clip(1)])
    }
}
