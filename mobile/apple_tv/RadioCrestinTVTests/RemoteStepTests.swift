import XCTest
@testable import RadioCrestinTV

/// The remote's station buttons: next / previous track, fast-forward and
/// rewind (the system's skips) and a TV remote's channel buttons. On a
/// live station they all change the station, as the player's previous /
/// next buttons do; on a playlist the skips still skip through the item.
@MainActor
final class RemoteStepTests: XCTestCase {

    func test_the_skips_change_a_radio_station() async throws {
        let (appState, playback) = try await tunedIn()
        let (before, after) = try neighbours(in: appState)

        XCTAssertEqual(playback.handle(.skip(10)), .success)
        XCTAssertEqual(appState.currentStation?.id, after.id)

        XCTAssertEqual(playback.handle(.skip(-10)), .success)
        XCTAssertEqual(playback.handle(.skip(-10)), .success)
        XCTAssertEqual(appState.currentStation?.id, before.id)
    }

    func test_next_and_previous_change_a_radio_station() async throws {
        let (appState, playback) = try await tunedIn()
        let (before, after) = try neighbours(in: appState)

        XCTAssertEqual(playback.handle(.next), .success)
        XCTAssertEqual(appState.currentStation?.id, after.id)
        XCTAssertEqual(playback.handle(.previous), .success)
        XCTAssertEqual(playback.handle(.previous), .success)
        XCTAssertEqual(appState.currentStation?.id, before.id)
    }

    /// The channel buttons' step.
    func test_a_step_moves_to_the_station_after_or_before() async throws {
        let (appState, playback) = try await tunedIn()
        let (before, after) = try neighbours(in: appState)

        XCTAssertTrue(playback.step(by: 1))
        XCTAssertEqual(appState.currentStation?.id, after.id)
        XCTAssertTrue(playback.step(by: -1))
        XCTAssertTrue(playback.step(by: -1))
        XCTAssertEqual(appState.currentStation?.id, before.id)
    }

    func test_nothing_steps_before_a_station_plays() async throws {
        let (appState, playback) = try await tunedIn(selecting: nil)

        XCTAssertFalse(playback.step(by: 1))
        XCTAssertNil(appState.currentStation)
    }

    // MARK: - Helpers

    /// The stations before and after the one that plays, in the order
    /// previous / next walk.
    private func neighbours(in appState: AppState) throws -> (Station, Station) {
        let current = try XCTUnwrap(appState.currentStation)
        return (
            try XCTUnwrap(appState.previousStation(before: current)),
            try XCTUnwrap(appState.nextStation(after: current))
        )
    }

    /// Stations a, b and c, playing `selecting` (none: nil) through a
    /// coordinator of its own. The streams go to a server that never
    /// answers: the station stays connecting, and nothing plays.
    private func tunedIn(
        selecting slug: String? = "b"
    ) async throws -> (AppState, PlaybackCoordinator) {
        let suite = "RemoteStepTests.\(UUID().uuidString)"
        let server = try SilentServer()
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
            _ = server
        }
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: UserDefaults(suiteName: suite) ?? .standard,
            catalogCache: StationCatalogCache(fileURL: nil),
            reportListening: { _, _ in }
        )
        try StubAPIProtocol.serve(
            ["a", "b", "c"].enumerated().map {
                station($1, id: $0 + 1, stream: server.stream("MP3", at: "/\($1).mp3"))
            }
        )
        await appState.loadStations()
        XCTAssertNil(appState.loadError)
        let playback = PlaybackCoordinator()
        playback.start(appState: appState, songRatings: SongRatings())
        addTeardownBlock { playback.player.stop() }
        if let slug, let station = appState.stations.first(where: { $0.slug == slug }) {
            appState.selectStation(station)
        }
        return (appState, playback)
    }

    private func station(
        _ slug: String,
        id: Int,
        stream: StationStream? = nil
    ) -> Station {
        Station(
            id: id,
            slug: slug,
            title: slug.capitalized,
            order: id,
            thumbnailUrl: nil,
            totalListeners: nil,
            stationStreams: [
                stream ?? StationStream(order: 0, type: "MP3", streamUrl: "https://x/\(slug).mp3"),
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
