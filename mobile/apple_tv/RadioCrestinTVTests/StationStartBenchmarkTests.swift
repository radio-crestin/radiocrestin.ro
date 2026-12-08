import AVFoundation
import XCTest
@testable import RadioCrestinTV

/// How fast stations start on the live catalog and the real network: the
/// numbers behind the start-time work, not a check. Off unless asked for:
///
///     TEST_RUNNER_RC_BENCHMARK=1 xcodebuild test … \
///       -only-testing:RadioCrestinTVTests/StationStartBenchmarkTests
///
/// Each start prints a `BENCH` line, in milliseconds from the press:
/// `call` the synchronous work of the press, `frame` the frame committed
/// after it, then the item given to AVPlayer, ready, playing
/// (`timeControlStatus`), and `audible`, when the playhead started moving
/// (worked back from its progress, read every 5 ms).
@MainActor
final class StationStartBenchmarkTests: XCTestCase {

    override func setUp() async throws {
        try XCTSkipUnless(
            ProcessInfo.processInfo.environment["RC_BENCHMARK"] == "1",
            "A benchmark on the real network: RC_BENCHMARK=1 runs it"
        )
    }

    // MARK: - Scenarios

    /// Next presses through backend radio HLS stations (2-minute start
    /// variant, through the hold proxy): the listener's usual start.
    func test_backend_hls_starts() async throws {
        let catalog = try await liveCatalog()
        let stations = catalog.filter(isBackendHls).prefix(Self.runs)
        let player = makePlayer()
        defer { player.stop() }
        var samples: [Sample] = []
        for station in stations {
            samples.append(try await start(station, on: player))
            try await Task.sleep(for: .seconds(1))
        }
        report("backend HLS", samples)
    }

    /// Aripi Spre Cer: direct MP3 streams only, with their gain applied by
    /// the player's volume.
    func test_aripi_spre_cer_direct_starts() async throws {
        let catalog = try await liveCatalog()
        let stations = catalog.filter { $0.slug.hasPrefix("aripi-spre-cer") }
        XCTAssertFalse(stations.isEmpty)
        let player = makePlayer()
        defer { player.stop() }
        var samples: [Sample] = []
        for station in (stations + stations).prefix(Self.runs) {
            samples.append(try await start(station, on: player))
            print("BENCH   gain \(station.slug): volume \(player.avPlayer.volume)")
            try await Task.sleep(for: .seconds(1))
        }
        report("Aripi Spre Cer direct", samples)
    }

    /// The same stations started on each of their streams in turn: our
    /// HLS through the hold proxy (2-minute variant), the same HLS live,
    /// and the station's direct stream.
    func test_stream_choice() async throws {
        let catalog = try await liveCatalog()
        let both = catalog.filter { station in
            isBackendHls(station)
                && station.orderedStreams.contains { !$0.isHls }
        }.prefix(Self.runs)
        let player = makePlayer()
        defer { player.stop() }
        var hls2m: [Sample] = [], hlsLive: [Sample] = [], direct: [Sample] = []
        for station in both {
            let hls = only(station, streams: { $0.isHls })
            let mp3 = only(station, streams: { !$0.isHls })
            player.setSeekMode(.twoMinutes)
            hls2m.append(try await start(hls, on: player, label: "hls-2m"))
            try await Task.sleep(for: .seconds(1))
            player.setSeekMode(.instant)
            hlsLive.append(try await start(hls, on: player, label: "hls-live"))
            try await Task.sleep(for: .seconds(1))
            direct.append(try await start(mp3, on: player, label: "direct"))
            try await Task.sleep(for: .seconds(1))
        }
        player.setSeekMode(.default)
        report("HLS 2 min (proxy)", hls2m)
        report("HLS live (proxy)", hlsLive)
        report("direct stream", direct)
    }

    /// Five next presses 150 ms apart, through the app's coordinator, from
    /// a backend HLS station that plays: what each press costs the main
    /// thread, how many items the in-between stations load, and how soon
    /// the last one plays.
    func test_five_rapid_next_presses() async throws {
        let (appState, playback) = try await coordinator()
        defer { playback.player.stop() }
        let order = appState.stations.filter(isBackendHls).map(\.id)
        let first = try XCTUnwrap(appState.stations.first { $0.id == order[0] })
        StationStartTimeline.shared.pressed()
        appState.selectStation(first, browsingOrder: order)
        _ = try await measure(playback.player, since: Self.now)
        try await Task.sleep(for: .seconds(2))

        let items = ItemCounter(playback.player.avPlayer)
        var frames: [Double] = []
        StationStartTimeline.shared.onMilestone = { start, milestone in
            if milestone == .frame, let ms = start.elapsed(to: .frame) {
                frames.append(ms * 1000)
            }
        }
        defer { StationStartTimeline.shared.onMilestone = nil }
        var calls: [Double] = []
        var pressedAt = Self.now
        for press in 1...5 {
            pressedAt = Self.now
            XCTAssertTrue(playback.skip(by: 1))
            calls.append((Self.now - pressedAt) * 1000)
            if press < 5 { try await Task.sleep(for: .milliseconds(150)) }
        }
        let last = try await measure(playback.player, since: pressedAt)
        let expected = order[5 % order.count]
        XCTAssertEqual(appState.currentStation?.id, expected)
        print("BENCH rapid: press calls (ms) \(calls.map(Self.ms))")
        print("BENCH rapid: press frames (ms) \(frames.map(Self.ms))")
        print("BENCH rapid: items loaded during the run \(items.count)")
        print("BENCH rapid: last press → \(last.line)")
    }

    // MARK: - Measuring

    private static let runs = 6

    private struct Sample {
        var call: Double?
        var frame: Double?
        var item: Double?
        var ready: Double?
        var playing: Double?
        var audible: Double?

        var line: String {
            [("call", call), ("frame", frame), ("item", item),
             ("ready", ready), ("playing", playing), ("audible", audible)]
                .map { "\($0) \($1.map { StationStartBenchmarkTests.ms($0 * 1000) } ?? "–")" }
                .joined(separator: ", ")
        }
    }

    private static var now: TimeInterval { ProcessInfo.processInfo.systemUptime }

    nonisolated private static func ms(_ value: Double) -> String { String(Int(value.rounded())) }

    /// Starts `station` as a press would and times it.
    private func start(
        _ station: Station, on player: AudioPlayer, label: String? = nil
    ) async throws -> Sample {
        let timeline = StationStartTimeline.shared
        var frame: Double?
        timeline.onMilestone = { start, milestone in
            if milestone == .frame { frame = start.elapsed(to: .frame) }
        }
        defer { timeline.onMilestone = nil }
        let pressedAt = Self.now
        timeline.pressed()
        player.play(station)
        let call = Self.now - pressedAt
        var sample = try await measure(player, since: pressedAt)
        sample.call = call
        sample.frame = frame
        print("BENCH   \(label ?? "") \(station.slug): \(sample.line)")
        return sample
    }

    /// Watches `player` every 5 ms until its playhead moves, for up to 15 s.
    private func measure(
        _ player: AudioPlayer, since pressedAt: TimeInterval
    ) async throws -> Sample {
        let avPlayer = player.avPlayer
        var sample = Sample()
        var playheadAtPlaying: Double?
        while Self.now - pressedAt < 15 {
            let elapsed = Self.now - pressedAt
            let item = avPlayer.currentItem
            if sample.item == nil, item != nil { sample.item = elapsed }
            if sample.ready == nil, item?.status == .readyToPlay {
                sample.ready = elapsed
            }
            if item?.status == .readyToPlay, avPlayer.timeControlStatus == .playing {
                let playhead = avPlayer.currentTime().seconds
                if let start = playheadAtPlaying {
                    if playhead > start + 0.05 {
                        // When the playhead left `start`, at rate 1.
                        sample.audible = elapsed - (playhead - start)
                        return sample
                    }
                } else {
                    sample.playing = elapsed
                    playheadAtPlaying = playhead
                }
            }
            try await Task.sleep(for: .milliseconds(5))
        }
        return sample
    }

    private func report(_ name: String, _ samples: [Sample]) {
        func median(_ key: KeyPath<Sample, Double?>) -> String {
            let values = samples.compactMap { $0[keyPath: key] }.sorted()
            guard !values.isEmpty else { return "–" }
            return Self.ms(values[values.count / 2] * 1000)
        }
        let failed = samples.filter { $0.audible == nil }.count
        print("BENCH \(name) median of \(samples.count): call \(median(\.call)), frame \(median(\.frame)), item \(median(\.item)), ready \(median(\.ready)), playing \(median(\.playing)), audible \(median(\.audible)); never audible: \(failed)")
    }

    // MARK: - Setup

    private func makePlayer() -> AudioPlayer {
        AudioPlayer(reportError: { _, _, _ in })
    }

    private func liveCatalog() async throws -> [Station] {
        try await StationRepository().fetchCatalog().stations
            .filter { $0.kind == .radio }
    }

    /// Radio whose first stream is the backend's HLS.
    private func isBackendHls(_ station: Station) -> Bool {
        guard station.kind == .radio,
              let first = station.orderedStreams.first,
              first.isHls,
              let host = URL(string: first.streamUrl)?.host
        else { return false }
        return HlsStartVariant.hosts.contains(host)
    }

    private func only(_ station: Station, streams keep: (StationStream) -> Bool) -> Station {
        var copy = Station(
            id: station.id,
            slug: station.slug,
            title: station.title,
            order: station.order,
            thumbnailUrl: station.thumbnailUrl,
            totalListeners: station.totalListeners,
            stationStreams: station.stationStreams.filter(keep),
            uptime: station.uptime,
            nowPlaying: station.nowPlaying,
            reviewsStats: station.reviewsStats,
            stationType: station.stationType,
            playlistItems: station.playlistItems,
            hlsDvrStreamUrl: station.hlsDvrStreamUrl
        )
        copy.audioGainDb = station.audioGainDb
        return copy
    }

    /// The app's state and coordinator on the live catalog, on defaults
    /// and a saved catalog of their own, reporting nothing.
    private func coordinator() async throws -> (AppState, PlaybackCoordinator) {
        let suite = "StationStartBenchmarkTests.\(UUID().uuidString)"
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: suite) }
        let appState = AppState(
            defaults: UserDefaults(suiteName: suite) ?? .standard,
            catalogCache: StationCatalogCache(fileURL: nil),
            reportListening: { _, _ in }
        )
        await appState.loadStations()
        XCTAssertNil(appState.loadError)
        let playback = PlaybackCoordinator()
        playback.start(appState: appState, songRatings: SongRatings(
            defaults: UserDefaults(suiteName: suite) ?? .standard
        ))
        return (appState, playback)
    }
}

/// Counts the items a player is given.
private final class ItemCounter {
    private(set) var count = 0
    private var observation: NSKeyValueObservation?

    init(_ player: AVPlayer) {
        observation = player.observe(\.currentItem, options: [.new]) {
            [weak self] player, _ in
            if player.currentItem != nil { self?.count += 1 }
        }
    }
}
