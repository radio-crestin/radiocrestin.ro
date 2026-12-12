import AVFoundation
import UIKit
import XCTest
@testable import RadioCrestinTV

/// Changing station: a pick starts its station once the frame that shows
/// it is drawn, a run of quick picks loads only the station it stops on,
/// and the hold proxy's check is not repeated for every station. The
/// streams go to a `SilentServer`: items stay connecting, and only what
/// the engine loads is checked.
@MainActor
final class StationSwitchTests: XCTestCase {

    // MARK: - A start that waits for a run to settle

    func test_a_settling_start_shows_the_station_connecting_and_loads_it_later() async throws {
        let server = try SilentServer()
        let player = makePlayer()
        defer { player.stop() }

        player.play(station(1, server.stream("MP3", at: "/one.mp3")), afterSettling: 0.15)

        XCTAssertEqual(player.state, .connecting("S1"))
        XCTAssertTrue(player.wantsToPlay)
        XCTAssertNil(player.avPlayer.currentItem, "nothing loads during the wait")
        let loaded = await eventually { player.avPlayer.currentItem != nil }
        XCTAssertTrue(loaded)
        XCTAssertEqual(path(of: player.avPlayer.currentItem), "/one.mp3")
    }

    func test_a_settling_start_stops_what_played() throws {
        let server = try SilentServer()
        let player = makePlayer()
        defer { player.stop() }
        player.play(station(1, server.stream("MP3", at: "/one.mp3")))
        XCTAssertNotNil(player.avPlayer.currentItem)

        player.play(station(2, server.stream("MP3", at: "/two.mp3")), afterSettling: 0.3)

        XCTAssertNil(player.avPlayer.currentItem)
        XCTAssertEqual(player.state, .connecting("S2"))
    }

    func test_a_pause_during_the_wait_cancels_the_start() async throws {
        let server = try SilentServer()
        let player = makePlayer()
        defer { player.stop() }
        player.play(station(1, server.stream("MP3", at: "/one.mp3")), afterSettling: 0.15)

        player.togglePlayPause()
        try await Task.sleep(for: .milliseconds(300))

        XCTAssertEqual(player.state, .paused("S1"))
        XCTAssertNil(player.avPlayer.currentItem)
    }

    func test_a_stop_during_the_wait_cancels_the_start() async throws {
        let server = try SilentServer()
        let player = makePlayer()
        player.play(station(1, server.stream("MP3", at: "/one.mp3")), afterSettling: 0.15)

        player.stop()
        try await Task.sleep(for: .milliseconds(300))

        XCTAssertEqual(player.state, .idle)
        XCTAssertNil(player.avPlayer.currentItem)
    }

    /// The listener presses on: the station in between never loads.
    func test_another_station_during_the_wait_replaces_it() async throws {
        let server = try SilentServer()
        let player = makePlayer()
        defer { player.stop() }
        let items = LoadedPaths(player.avPlayer)

        player.play(station(1, server.stream("MP3", at: "/one.mp3")), afterSettling: 0.15)
        player.play(station(2, server.stream("MP3", at: "/two.mp3")), afterSettling: 0.15)
        let loaded = await eventually { player.avPlayer.currentItem != nil }
        try await Task.sleep(for: .milliseconds(300))

        XCTAssertTrue(loaded)
        XCTAssertEqual(items.paths, ["/two.mp3"])
    }

    // MARK: - Picks through the coordinator

    /// The audio's first steps wait for the frame that shows the station:
    /// right after the pick nothing has loaded, and the station starts on
    /// its own soon after.
    func test_a_pick_starts_its_station_once_the_frame_is_drawn() async throws {
        let (appState, playback) = try await coordinator(stations: 2)
        let first = try XCTUnwrap(appState.stations.first)

        appState.selectStation(first)

        XCTAssertNil(playback.player.avPlayer.currentItem)
        let started = await eventually {
            playback.player.avPlayer.currentItem != nil
        }
        XCTAssertTrue(started)
        XCTAssertEqual(playback.player.state, .connecting(first.title))
    }

    /// Five next presses in a row: the screen follows each of them, and
    /// besides the first (which may be the only one) only the last
    /// station loads.
    func test_quick_next_presses_load_only_the_station_they_stop_on() async throws {
        let (appState, playback) = try await coordinator(stations: 7)
        let first = try XCTUnwrap(appState.stations.first)
        appState.selectStation(first)
        _ = await eventually { playback.player.avPlayer.currentItem != nil }
        // Past the run's gap: the presses below start a new run.
        try await Task.sleep(for: .seconds(StationLoadSchedule.runGap))
        let items = LoadedPaths(playback.player.avPlayer)
        var expected: [String] = []
        var walked = first
        for _ in 1...5 {
            walked = try XCTUnwrap(appState.nextStation(after: walked))
            expected.append(walked.slug)
        }

        var shown: [String] = []
        for _ in 1...5 {
            XCTAssertTrue(playback.skip(by: 1))
            shown.append(appState.currentStation?.slug ?? "")
            try await Task.sleep(for: .milliseconds(100))
        }
        let settled = await eventually { items.paths.count == 2 }
        try await Task.sleep(for: .milliseconds(500))

        XCTAssertEqual(shown, expected)
        XCTAssertTrue(settled)
        XCTAssertEqual(items.paths, ["/\(expected[0]).mp3", "/\(expected[4]).mp3"])
        XCTAssertEqual(path(of: playback.player.avPlayer.currentItem), "/\(expected[4]).mp3")
    }

    // MARK: - The forward buffer at the start

    /// AVPlayer starts sooner on a small forward buffer; the full one
    /// comes once the audio plays (on the real network, see
    /// `StationStartBenchmarkTests.test_hls_start_buffer`).
    func test_a_live_item_starts_with_a_small_forward_buffer() throws {
        let server = try SilentServer()
        let player = makePlayer()
        defer { player.stop() }

        player.play(station(1, server.stream("MP3", at: "/one.mp3")))

        XCTAssertEqual(player.forwardBufferDuration, 2)
    }

    /// Once the audio plays, the item asks for the full live buffer, so a
    /// slow network finds the usual reserve.
    func test_the_forward_buffer_is_raised_once_the_audio_plays() async throws {
        let player = makePlayer()
        defer { player.stop() }
        let silence = try silentAudioFile(seconds: 20)
        defer { try? FileManager.default.removeItem(at: silence) }

        player.play(station(1, StationStream(
            order: 0, type: "MP3", streamUrl: silence.absoluteString
        )))
        let plays = await eventually(timeout: 5) { player.state == .playing("S1") }

        XCTAssertTrue(plays)
        XCTAssertEqual(player.forwardBufferDuration, 30)
    }

    // MARK: - The hold proxy's check

    /// Once the proxy answered, the next station's item goes to AVPlayer
    /// in the call that starts it, without the check's wait.
    func test_the_hold_proxy_is_checked_once_then_trusted() async throws {
        let server = try SilentServer()
        let player = AudioPlayer(
            reportError: { _, _, _ in },
            originHosts: ["127.0.0.1"],
            isHoldProxyEnabled: { true }
        )
        player.setSeekMode(.instant)
        defer { player.stop() }

        player.play(station(1, server.stream("HLS", at: "/one/index.m3u8")))
        XCTAssertNil(player.avPlayer.currentItem, "the first load waits for the check")
        let loaded = await eventually { player.avPlayer.currentItem != nil }
        XCTAssertTrue(loaded)
        XCTAssertTrue(player.holdProxyIsListening)
        XCTAssertNotEqual(port(of: player.avPlayer.currentItem), Int(server.port))

        player.play(station(2, server.stream("HLS", at: "/two/index.m3u8")))

        XCTAssertNotNil(player.avPlayer.currentItem)
        XCTAssertNotEqual(port(of: player.avPlayer.currentItem), Int(server.port),
                          "still through the proxy")
    }

    func test_the_hold_proxy_is_checked_again_after_the_background() async throws {
        let server = try SilentServer()
        let player = AudioPlayer(
            reportError: { _, _, _ in },
            originHosts: ["127.0.0.1"],
            isHoldProxyEnabled: { true }
        )
        player.setSeekMode(.instant)
        defer { player.stop() }
        player.play(station(1, server.stream("HLS", at: "/one/index.m3u8")))
        _ = await eventually { player.holdProxyIsListening }

        NotificationCenter.default.post(
            name: UIApplication.didEnterBackgroundNotification, object: nil
        )

        XCTAssertFalse(player.holdProxyIsListening)
        player.play(station(2, server.stream("HLS", at: "/two/index.m3u8")))
        XCTAssertNil(player.avPlayer.currentItem, "checked again first")
        let loaded = await eventually { player.avPlayer.currentItem != nil }
        XCTAssertTrue(loaded)
    }

    // MARK: - Helpers

    private func makePlayer() -> AudioPlayer {
        AudioPlayer(reportError: { _, _, _ in })
    }

    private func station(_ id: Int, _ stream: StationStream) -> Station {
        Station(
            id: id,
            slug: "s\(id)",
            title: "S\(id)",
            order: id,
            thumbnailUrl: nil,
            totalListeners: nil,
            stationStreams: [stream],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: nil,
            reviewsStats: nil,
            stationType: nil,
            playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }

    /// A WAV file of `seconds` of silence, which AVPlayer plays at once.
    private func silentAudioFile(seconds: Double) throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("silence-\(UUID().uuidString).wav")
        let format = try XCTUnwrap(AVAudioFormat(
            standardFormatWithSampleRate: 8_000, channels: 1
        ))
        let frames = AVAudioFrameCount(seconds * format.sampleRate)
        let buffer = try XCTUnwrap(
            AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frames)
        )
        buffer.frameLength = frames
        let file = try AVAudioFile(forWriting: url, settings: format.settings)
        try file.write(from: buffer)
        return url
    }

    private func path(of item: AVPlayerItem?) -> String? {
        (item?.asset as? AVURLAsset)?.url.path
    }

    private func port(of item: AVPlayerItem?) -> Int? {
        (item?.asset as? AVURLAsset)?.url.port
    }

    /// The app's state and coordinator on `stations` stations (s1, s2, …)
    /// whose streams go to a server that never answers, kept open until
    /// the test ends.
    private func coordinator(
        stations count: Int
    ) async throws -> (AppState, PlaybackCoordinator) {
        let suite = "StationSwitchTests.\(UUID().uuidString)"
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
        try StubAPIProtocol.serve((1...count).map {
            station($0, server.stream("MP3", at: "/s\($0).mp3"))
        })
        await appState.loadStations()
        XCTAssertNil(appState.loadError)
        let playback = PlaybackCoordinator()
        playback.start(appState: appState, songRatings: SongRatings(
            defaults: UserDefaults(suiteName: suite) ?? .standard
        ))
        addTeardownBlock { playback.player.stop() }
        return (appState, playback)
    }
}

/// The paths of the items a player is given, in order.
@MainActor
private final class LoadedPaths {
    private(set) var paths: [String] = []
    private var observation: NSKeyValueObservation?

    init(_ player: AVPlayer) {
        observation = player.observe(\.currentItem, options: [.new]) {
            [weak self] player, _ in
            guard let url = (player.currentItem?.asset as? AVURLAsset)?.url
            else { return }
            MainActor.assumeIsolated { self?.paths.append(url.path) }
        }
    }
}
