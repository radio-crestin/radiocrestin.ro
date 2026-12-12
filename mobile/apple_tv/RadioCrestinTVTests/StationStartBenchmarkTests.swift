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

    /// Pause, wait, play again, through the coordinator as the play button
    /// does (the user: "after pausing a station, i press again the start
    /// but it's not working"). Prints every state of the player.
    func test_resume_after_pause() async throws {
        let (appState, playback) = try await coordinator()
        defer { playback.player.stop() }
        let player = playback.player
        let states = player.$state.sink { print("BENCH   state \($0)") }
        defer { states.cancel() }
        let hls = try XCTUnwrap(appState.stations.first(where: isBackendHls))
        let direct = try XCTUnwrap(appState.stations.first { $0.slug == "aripi-spre-cer" })
        let waits = (ProcessInfo.processInfo.environment["RC_RESUME_WAITS"] ?? "5")
            .split(separator: ",").compactMap { Int($0) }
        for station in [hls, direct] {
            for wait in waits {
                appState.selectStation(station)
                let played = await eventually(timeout: 15) { player.state == .playing(station.title) }
                print("BENCH resume \(station.slug): playing first \(played)")
                playback.togglePlayback()
                try await Task.sleep(for: .seconds(wait))
                print("BENCH resume \(station.slug): play after \(wait) s paused")
                playback.togglePlayback()
                let resumed = await eventually(timeout: 15) {
                    player.state == .playing(station.title)
                        && player.avPlayer.timeControlStatus == .playing
                }
                let item = player.avPlayer.currentItem
                print("BENCH resume \(station.slug) after \(wait) s: resumed \(resumed), "
                      + "state \(player.state), timeControl \(player.avPlayer.timeControlStatus.rawValue), "
                      + "item \((item?.asset as? AVURLAsset)?.url.absoluteString ?? "none"), "
                      + "status \(item?.status.rawValue ?? -1), error \(String(describing: item?.error)), "
                      + "waiting \(player.avPlayer.reasonForWaitingToPlay?.rawValue ?? "-")")
                XCTAssertTrue(resumed, "\(station.slug) after \(wait) s")
            }
        }
    }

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

    // MARK: - Maintenance

    /// Backend radio HLS stations with a direct stream, started while the
    /// HLS origin answers its maintenance 404 (Cloudflare's static page):
    /// how soon the direct stream plays, and every item the engine loads on
    /// the way, timed from the press. The stations come from the catalog
    /// the app saved last, else the one it ships (the API is in
    /// maintenance too).
    func test_maintenance_fallback() async throws {
        let saved = try XCTUnwrap(
            StationCatalogCache().load() ?? StationCatalogCache.app.loadBundled()
        )
        let stations = saved.stations.filter { station in
            station.kind == .radio && isBackendHls(station)
                && station.orderedStreams.contains { !$0.isHls }
        }.prefix(Self.runs)
        for holdProxy in [true, false] {
            let label = holdProxy ? "through the hold proxy" : "direct"
            let player = AudioPlayer(
                reportError: { _, _, _ in },
                isHoldProxyEnabled: { holdProxy }
            )
            defer { player.stop() }
            var samples: [Sample] = []
            for station in stations {
                let loads = ItemLog(player.avPlayer)
                samples.append(try await start(station, on: player, label: label))
                print("BENCH     loads: \(loads.lines)")
                try await Task.sleep(for: .seconds(1))
            }
            report("maintenance fallback, \(label)", samples)
        }
    }

    /// The app as it runs while the live API answers its maintenance
    /// notice: the catalog it saved, the coordinator's tune-in of backend
    /// HLS stations, and how soon each plays. With the notice, HLS is left
    /// out: the first item is the station's own stream.
    func test_maintenance_app_start() async throws {
        let suite = "StationStartBenchmarkTests.\(UUID().uuidString)"
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: suite) }
        let defaults = UserDefaults(suiteName: suite) ?? .standard
        let appState = AppState(defaults: defaults, reportListening: { _, _ in })
        defer { appState.stopPeriodicLoop() }
        let started = Self.now
        await appState.loadStations()
        let notice = try XCTUnwrap(appState.maintenance, "The API is not under maintenance")
        print("BENCH maintenance: notice after \(Self.ms((Self.now - started) * 1000)) ms: \(notice.text)")
        let playback = PlaybackCoordinator()
        playback.start(appState: appState, songRatings: SongRatings(defaults: defaults))
        defer { playback.player.stop() }
        XCTAssertTrue(playback.player.skipsHls)
        let stations = appState.stations.filter { station in
            isBackendHls(station) && station.orderedStreams.contains { !$0.isHls }
        }.prefix(Self.runs)
        var samples: [Sample] = []
        for station in stations {
            let loads = ItemLog(playback.player.avPlayer)
            let pressedAt = Self.now
            appState.selectStation(station, browsingOrder: stations.map(\.id))
            let sample = try await measure(playback.player, since: pressedAt)
            print("BENCH   app \(station.slug): \(sample.line); loads \(loads.lines)")
            XCTAssertNil(appState.currentStation?.totalListeners)
            samples.append(sample)
            // Nothing of it left for the next press to measure.
            playback.player.stop()
            try await Task.sleep(for: .seconds(1))
        }
        report("maintenance, the app's tune-in", samples)
    }

    /// The stations whose own streams are plain http:// (Icecast servers
    /// without TLS), from the catalog the app ships: they play only with
    /// the app's App Transport Security exception (`NSAllowsArbitraryLoads`
    /// in project.yml). Each is started on that stream, HLS left out.
    func test_http_direct_streams() async throws {
        let catalog = try XCTUnwrap(StationCatalogCache.app.loadBundled())
        let stations = catalog.stations.filter { station in
            let direct = station.orderedStreams.filter { !$0.isHls }
            return !direct.isEmpty && direct.allSatisfy { $0.streamUrl.hasPrefix("http://") }
        }
        print("BENCH http-only direct streams: \(stations.count)")
        let player = makePlayer()
        player.skipsHls = true
        defer { player.stop() }
        var samples: [Sample] = []
        for station in stations {
            samples.append(try await start(station, on: player, label: "http"))
            player.stop()
            try await Task.sleep(for: .milliseconds(500))
        }
        report("http:// direct streams", samples)
    }

    // MARK: - AVPlayer's knobs

    /// One way to start an item on a bare AVPlayer.
    private struct Knobs {
        let name: String
        var waits = true
        var playImmediately = false
        var forwardBuffer: TimeInterval = 0
        /// The asset loads its `isPlayable` this long before the press.
        var prewarm: Duration?
        /// The forward buffer is raised to this once the playhead moves.
        var raisesBufferTo: TimeInterval?
    }

    /// The direct streams (MP3/AAC), started with AVPlayer's stall wait on
    /// (the engine's way) and off, then watched for 8 s for stalls.
    func test_direct_stream_knobs() async throws {
        let catalog = try await liveCatalog()
        let urls = catalog.compactMap { station -> URL? in
            guard station.slug.hasPrefix("aripi-spre-cer")
                    || ["radio-calea-spre-cer", "rve-bacau", "cross-one"].contains(station.slug),
                  let direct = station.orderedStreams.first(where: { !$0.isHls })
            else { return nil }
            return AudioPlayer.trackedURL(for: direct.streamUrl)
        }
        try await compare(urls, [
            Knobs(name: "wait on (now)"),
            Knobs(name: "wait off, play()", waits: false),
            Knobs(name: "wait off, playImmediately", waits: false, playImmediately: true),
            Knobs(name: "wait on, prewarmed 3 s", prewarm: .seconds(3)),
        ])
    }

    /// The direct streams' forward buffer at the start, in turns: 30 s
    /// (the engine's full live buffer) against 2 s raised to 30 s once
    /// the audio plays.
    func test_direct_stream_start_buffer() async throws {
        let catalog = try await liveCatalog()
        let urls = catalog.compactMap { station -> URL? in
            guard station.slug.hasPrefix("aripi-spre-cer")
                    || ["rve-sibiu", "rve-bacau", "cross-one", "radio-ekklesia"].contains(station.slug),
                  let direct = station.orderedStreams.first(where: { !$0.isHls })
            else { return nil }
            return AudioPlayer.trackedURL(for: direct.streamUrl)
        }
        try await compare(urls, [
            Knobs(name: "direct buffer 30 s", forwardBuffer: 30),
            Knobs(name: "direct buffer 2 s, then 30 s", forwardBuffer: 2, raisesBufferTo: 30),
        ], rotating: true)
    }

    /// Backend radio HLS through the hold proxy, 2-minute variant.
    func test_hls_knobs() async throws {
        let catalog = try await liveCatalog()
        let proxy = HlsHoldProxy(allowedHosts: HlsStartVariant.hosts)
        let isRunning = await proxy.ensureRunning()
        XCTAssertTrue(isRunning)
        let urls = catalog.filter(isBackendHls).prefix(Self.runs).compactMap { station in
            station.orderedStreams.first.flatMap { AudioPlayer.trackedURL(for: $0.streamUrl) }
                .flatMap { HlsStartVariant.url(for: $0, mode: .twoMinutes) }
        }
        try await compare(urls, [
            Knobs(name: "wait on, buffer 150 s (now)", forwardBuffer: 150),
            Knobs(name: "wait on, buffer 2 s", forwardBuffer: 2),
            Knobs(name: "wait off, play()", waits: false, forwardBuffer: 150),
            Knobs(name: "wait on, prewarmed 3 s", forwardBuffer: 150, prewarm: .seconds(3)),
        ], through: proxy)
    }

    /// The HLS forward buffer at the start: the engine's 150 s, 2 s, and
    /// 2 s raised to 150 s once the audio plays. The order of the three
    /// turns from one station to the next, so that none always comes first
    /// to a segment the CDN has not cached yet.
    func test_hls_start_buffer() async throws {
        let catalog = try await liveCatalog()
        let proxy = HlsHoldProxy(allowedHosts: HlsStartVariant.hosts)
        let isRunning = await proxy.ensureRunning()
        XCTAssertTrue(isRunning)
        let urls = catalog.filter(isBackendHls).dropFirst(6).prefix(9).compactMap { station in
            station.orderedStreams.first.flatMap { AudioPlayer.trackedURL(for: $0.streamUrl) }
                .flatMap { HlsStartVariant.url(for: $0, mode: .twoMinutes) }
        }
        try await compare(urls, [
            Knobs(name: "buffer 150 s (now)", forwardBuffer: 150),
            Knobs(name: "buffer 2 s", forwardBuffer: 2),
            Knobs(name: "buffer 2 s, then 150 s", forwardBuffer: 2, raisesBufferTo: 150),
        ], through: proxy, rotating: true)
    }

    /// Stations whose HLS and direct stream share an order: each stream,
    /// in turns.
    func test_tied_streams() async throws {
        let catalog = try await liveCatalog()
        let proxy = HlsHoldProxy(allowedHosts: HlsStartVariant.hosts)
        _ = await proxy.ensureRunning()
        for station in catalog where Set(station.stationStreams.map(\.order)).count < station.stationStreams.count {
            var urls: [(String, URL, Bool)] = []
            for stream in station.orderedStreams {
                guard let tracked = AudioPlayer.trackedURL(for: stream.streamUrl) else { continue }
                if stream.isHls, let variant = HlsStartVariant.url(for: tracked, mode: .twoMinutes) {
                    urls.append(("\(station.slug) HLS", variant, true))
                } else {
                    urls.append(("\(station.slug) direct", tracked, false))
                }
            }
            print("BENCH tie \(station.slug): API order \(station.orderedStreams.map(\.type))")
            for round in 0..<3 {
                for (name, url, isHls) in (round % 2 == 0 ? urls : urls.reversed()) {
                    let load = isHls ? proxy.wrap(url, session: proxy.beginSession()) ?? url : url
                    let (sample, _) = try await startBare(load, Knobs(name: name, forwardBuffer: isHls ? 150 : 0))
                    print("BENCH   \(name): \(sample.line)")
                }
            }
        }
    }

    private func compare(
        _ urls: [URL], _ variants: [Knobs], through proxy: HlsHoldProxy? = nil,
        rotating: Bool = false
    ) async throws {
        var results: [String: [Sample]] = [:]
        var stalls: [String: Int] = [:]
        for (index, url) in urls.enumerated() {
            let turn = rotating ? index % variants.count : 0
            for knobs in Array(variants[turn...] + variants[..<turn]) {
                let loadURL = proxy.flatMap { $0.wrap(url, session: $0.beginSession()) } ?? url
                let (sample, stalled) = try await startBare(loadURL, knobs)
                print("BENCH   \(knobs.name) \(url.host ?? "")\(url.path): \(sample.line), stalls \(stalled)")
                results[knobs.name, default: []].append(sample)
                stalls[knobs.name, default: 0] += stalled
            }
        }
        for knobs in variants {
            report("\(knobs.name)", results[knobs.name] ?? [])
            print("BENCH   \(knobs.name): stalls in the 8 s after the start, all runs: \(stalls[knobs.name] ?? 0)")
        }
    }

    /// Starts `url` on a fresh, muted AVPlayer as `knobs` say; times it,
    /// then counts the half-seconds in the next 8 s when the playhead did
    /// not move.
    private func startBare(_ url: URL, _ knobs: Knobs) async throws -> (Sample, Int) {
        let player = AVPlayer()
        player.isMuted = true
        player.automaticallyWaitsToMinimizeStalling = knobs.waits
        defer { player.replaceCurrentItem(with: nil) }
        let asset = AVURLAsset(url: url)
        if let prewarm = knobs.prewarm {
            _ = try? await asset.load(.isPlayable)
            try await Task.sleep(for: prewarm)
        }
        let pressedAt = Self.now
        let item = AVPlayerItem(asset: asset)
        item.preferredForwardBufferDuration = knobs.forwardBuffer
        player.replaceCurrentItem(with: item)
        if knobs.playImmediately {
            player.playImmediately(atRate: 1)
        } else {
            player.play()
        }
        var sample = Sample()
        var playheadAtPlaying: Double?
        while Self.now - pressedAt < 15, sample.audible == nil {
            let elapsed = Self.now - pressedAt
            if sample.ready == nil, item.status == .readyToPlay { sample.ready = elapsed }
            if item.status == .readyToPlay, player.timeControlStatus == .playing {
                let playhead = player.currentTime().seconds
                if let start = playheadAtPlaying {
                    if playhead > start + 0.05 {
                        sample.audible = elapsed - (playhead - start)
                    }
                } else {
                    sample.playing = elapsed
                    playheadAtPlaying = playhead
                }
            }
            try await Task.sleep(for: .milliseconds(5))
        }
        guard sample.audible != nil else { return (sample, 16) }
        if let raised = knobs.raisesBufferTo {
            item.preferredForwardBufferDuration = raised
        }
        var stalled = 0
        var last = player.currentTime().seconds
        for _ in 0..<16 {
            try await Task.sleep(for: .milliseconds(500))
            let now = player.currentTime().seconds
            if now < last + 0.25 { stalled += 1 }
            last = now
        }
        let ahead = item.loadedTimeRanges.map(\.timeRangeValue)
            .map { $0.end.seconds - last }.max() ?? 0
        print("BENCH     buffered ahead after 8 s: \(Int(ahead)) s")
        return (sample, stalled)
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

/// The URL of each item a player is given, timed from its creation.
private final class ItemLog {
    private(set) var lines: [String] = []
    private let start = ProcessInfo.processInfo.systemUptime
    private var observation: NSKeyValueObservation?

    init(_ player: AVPlayer) {
        observation = player.observe(\.currentItem, options: [.new]) {
            [weak self] player, _ in
            guard let self,
                  let url = (player.currentItem?.asset as? AVURLAsset)?.url
            else { return }
            let ms = Int((ProcessInfo.processInfo.systemUptime - start) * 1000)
            lines.append("\(ms) ms \(url.host ?? "")\(url.path.suffix(60))")
        }
    }
}
