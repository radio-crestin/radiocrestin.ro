import AVFoundation
import UIKit
import XCTest
@testable import RadioCrestinTV

/// Changing station: a pick starts its station once the frame that shows
/// it is drawn, each press of a quick run starts its own station at once,
/// and the hold proxy's check is not repeated for every station. The
/// streams go to a `SilentServer`: items stay connecting, and only what
/// the engine loads is checked.
@MainActor
final class StationSwitchTests: XCTestCase {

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
    /// each one loads its station at once in place of the one before, so
    /// the last one starts as soon as its press lands.
    func test_each_quick_next_press_loads_its_station_at_once() async throws {
        let (appState, playback) = try await coordinator(stations: 7)
        let first = try XCTUnwrap(appState.stations.first)
        appState.selectStation(first)
        _ = await eventually { playback.player.avPlayer.currentItem != nil }
        let items = LoadedPaths(playback.player.avPlayer)

        var walked = first
        for _ in 1...5 {
            walked = try XCTUnwrap(appState.nextStation(after: walked))
            XCTAssertTrue(playback.skip(by: 1))
            XCTAssertEqual(appState.currentStation?.slug, walked.slug)
            let slug = walked.slug
            let loaded = await eventually(timeout: 0.1) {
                self.path(of: playback.player.avPlayer.currentItem) == "/\(slug).mp3"
            }
            XCTAssertTrue(loaded, "\(slug) loads before the next press")
        }

        XCTAssertEqual(items.paths.count, 5)
        XCTAssertEqual(playback.player.state, .connecting(walked.title))
    }

    /// Two picks before a frame is drawn: only the one shown loads.
    func test_picks_within_one_frame_load_only_the_last() async throws {
        let (appState, playback) = try await coordinator(stations: 3)
        let items = LoadedPaths(playback.player.avPlayer)
        let first = try XCTUnwrap(appState.stations.first)
        let second = try XCTUnwrap(appState.nextStation(after: first))

        appState.selectStation(first)
        appState.selectStation(second)
        _ = await eventually { playback.player.avPlayer.currentItem != nil }
        await letQueuedWorkRun()

        XCTAssertEqual(items.paths, ["/\(second.slug).mp3"])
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

    // MARK: - Waking the idle screen over a paused station

    /// The idle screen comes over a paused station after a minute and takes
    /// the press that wakes it: the click meant for the play button plays
    /// the station again (the user: "after pausing a station, i press again
    /// the start but it's not working").
    func test_a_click_that_wakes_the_idle_screen_plays_a_paused_station() throws {
        let server = try SilentServer()
        let player = makePlayer()
        defer { player.stop() }
        player.play(station(1, server.stream("MP3", at: "/one.mp3")))
        player.togglePlayPause()
        XCTAssertEqual(player.state, .paused("S1"))
        XCTAssertNil(player.avPlayer.currentItem)

        player.restWoken(byClick: true)

        XCTAssertEqual(player.state, .connecting("S1"))
        XCTAssertEqual(path(of: player.avPlayer.currentItem), "/one.mp3")
    }

    func test_a_swipe_that_wakes_the_idle_screen_leaves_the_station_paused() throws {
        let server = try SilentServer()
        let player = makePlayer()
        defer { player.stop() }
        player.play(station(1, server.stream("MP3", at: "/one.mp3")))
        player.togglePlayPause()

        player.restWoken(byClick: false)

        XCTAssertEqual(player.state, .paused("S1"))
        XCTAssertNil(player.avPlayer.currentItem)
    }

    /// Over a station that plays, the click only wakes the screen: it does
    /// not pause.
    func test_a_click_that_wakes_the_idle_screen_leaves_a_playing_station_alone() throws {
        let server = try SilentServer()
        let player = makePlayer()
        defer { player.stop() }
        player.play(station(1, server.stream("MP3", at: "/one.mp3")))

        player.restWoken(byClick: true)

        XCTAssertEqual(player.state, .connecting("S1"))
        XCTAssertNotNil(player.avPlayer.currentItem)
    }

    /// The monitor tells a click from a swipe, and the next wake that is
    /// no click forgets it.
    func test_the_activity_monitor_remembers_whether_a_click_woke_the_screen() {
        let monitor = ActivityMonitor.shared

        monitor.wakingInputBegan(byClick: true)
        XCTAssertTrue(monitor.wokeByClick)
        monitor.wakingInputEnded()
        monitor.wake()
        XCTAssertFalse(monitor.wokeByClick)
        monitor.wakingInputBegan(byClick: false)
        XCTAssertFalse(monitor.wokeByClick)
        monitor.wakingInputEnded()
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
