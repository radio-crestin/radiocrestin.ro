import AVFoundation
import XCTest
@testable import RadioCrestinTV

/// The fireplace's files: downloaded first into the caches folder, kept
/// across launches, checked against the server once a day, replaced when
/// they change, and a failed download that leaves the fire out and is
/// tried again later. With a stream, the fire shows from it at once, and
/// its copy takes over at the end of a turn.

/// A server for the files: each address has a version (its ETag); it
/// answers 304 to the version asked for, and fails while `isDown`. A held
/// address answers only once released; a served one sends a real video.
private final class FakeMediaServer: @unchecked Sendable {
    private let lock = NSLock()
    private var versions: [String: String] = [:]
    private var down = false
    private var asked: [(url: String, etag: String?)] = []
    private var held: Set<String> = []
    private var bodies: [String: URL] = [:]

    func hold(_ url: String) { lock.withLock { _ = held.insert(url) } }
    func release(_ url: String) { lock.withLock { _ = held.remove(url) } }
    func serve(_ url: String, from file: URL) { lock.withLock { bodies[url] = file } }

    var isDown: Bool {
        get { lock.withLock { down } }
        set { lock.withLock { down = newValue } }
    }

    var requests: [(url: String, etag: String?)] { lock.withLock { asked } }
    var downloads: [String] {
        requests.filter { request in
            request.etag == nil || request.etag != version(of: request.url)
        }.map(\.url)
    }

    func publish(_ url: String, version: String) {
        lock.withLock { versions[url] = version }
    }

    func version(of url: String) -> String {
        lock.withLock { versions[url] ?? "v1" }
    }

    lazy var fetch: MediaFileCache.Fetch = { [unowned self] remote, etag, progress in
        let url = remote.absoluteString
        let isDown = self.lock.withLock {
            self.asked.append((url, etag))
            return self.down
        }
        while self.lock.withLock({ self.held.contains(url) }) {
            try await Task.sleep(for: .milliseconds(10))
        }
        let current = self.version(of: url)
        if isDown { throw URLError(.notConnectedToInternet) }
        if etag == current { return .notModified }
        progress(0.5)
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        if let body = self.lock.withLock({ self.bodies[url] }) {
            try FileManager.default.copyItem(at: body, to: file)
        } else {
            try Data("\(url) \(current)".utf8).write(to: file)
        }
        progress(1)
        let length = (try? FileManager.default.attributesOfItem(atPath: file.path))?[.size] as? Int64
        return .file(file, etag: current, length: length)
    }
}

/// Short silent videos made on the spot, standing in for the fire's
/// stream and its copy: one colour, at 24 frames a second.
private enum TestClips {
    static func make(_ name: String, seconds: Int = 1, gray: UInt8) async throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("\(name)-\(UUID().uuidString).mp4")
        let writer = try AVAssetWriter(outputURL: url, fileType: .mp4)
        let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
            AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: 64, AVVideoHeightKey: 64,
        ])
        let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
            kCVPixelBufferWidthKey as String: 64, kCVPixelBufferHeightKey as String: 64,
        ])
        writer.add(input)
        writer.startWriting()
        writer.startSession(atSourceTime: .zero)
        for frame in 0..<(seconds * 24) {
            while !input.isReadyForMoreMediaData { try await Task.sleep(for: .milliseconds(5)) }
            let buffer = try XCTUnwrap(frameBuffer(from: adaptor, gray: gray))
            adaptor.append(buffer, withPresentationTime: CMTime(value: CMTimeValue(frame), timescale: 24))
        }
        input.markAsFinished()
        await writer.finishWriting()
        return url
    }

    private static func frameBuffer(from adaptor: AVAssetWriterInputPixelBufferAdaptor, gray: UInt8) -> CVPixelBuffer? {
        guard let pool = adaptor.pixelBufferPool else { return nil }
        var buffer: CVPixelBuffer?
        CVPixelBufferPoolCreatePixelBuffer(nil, pool, &buffer)
        guard let buffer else { return nil }
        CVPixelBufferLockBaseAddress(buffer, [])
        memset(CVPixelBufferGetBaseAddress(buffer), Int32(gray), CVPixelBufferGetDataSize(buffer))
        CVPixelBufferUnlockBaseAddress(buffer, [])
        return buffer
    }
}

/// The address of what the player plays now.
@MainActor
private func playing(_ player: AVQueuePlayer?) -> URL? {
    (player?.currentItem?.asset as? AVURLAsset)?.url
}

@MainActor
private func waitFor(
    timeout: Duration = .seconds(3), _ condition: () -> Bool
) async throws {
    let end = ContinuousClock.now + timeout
    while !condition() {
        if ContinuousClock.now > end { return XCTFail("timed out") }
        try await Task.sleep(for: .milliseconds(20))
    }
}

/// A clock the tests move forward.
private final class Clock: @unchecked Sendable {
    var now = Date(timeIntervalSince1970: 1_800_000_000)
}

private func newFolder() -> URL {
    FileManager.default.temporaryDirectory
        .appendingPathComponent(UUID().uuidString, isDirectory: true)
}

private let hearthVideo = URL(string: "https://cdn.example.com/hearth.mp4")!
private let hearthSound = URL(string: "https://cdn.example.com/fire-crackle.m4a")!

@MainActor
final class MediaFileCacheTests: XCTestCase {
    private let defaults = UserDefaults(suiteName: UUID().uuidString)!
    private let folder = newFolder()
    private let server = FakeMediaServer()
    private let clock = Clock()

    override func tearDown() {
        try? FileManager.default.removeItem(at: folder)
        super.tearDown()
    }

    /// A launch of the app: a new cache over the same folder and settings.
    private func launch() -> MediaFileCache {
        MediaFileCache(folder: folder, defaults: defaults, key: "files",
                       fetch: server.fetch, now: { [clock] in clock.now })
    }

    func test_a_miss_downloads_the_file_into_the_cache() async throws {
        let cache = launch()
        XCTAssertNil(cache.cachedFile(for: hearthVideo))

        let file = try await cache.file(for: hearthVideo)

        XCTAssertEqual(file.deletingLastPathComponent().standardizedFileURL, folder.standardizedFileURL)
        XCTAssertTrue(FileManager.default.fileExists(atPath: file.path))
        XCTAssertEqual(server.downloads, [hearthVideo.absoluteString])
        XCTAssertEqual(cache.cachedFile(for: hearthVideo), file)
    }

    func test_a_hit_at_the_next_launch_asks_the_server_nothing() async throws {
        let first = try await launch().file(for: hearthVideo)
        clock.now += 3600

        let next = launch()
        XCTAssertEqual(next.cachedFile(for: hearthVideo), first, "kept across launches")
        let file = try await next.file(for: hearthVideo)

        XCTAssertEqual(file, first)
        XCTAssertEqual(server.requests.count, 1, "checked at most once a day")
    }

    func test_a_day_later_an_unchanged_file_costs_only_a_304() async throws {
        let first = try await launch().file(for: hearthVideo)
        clock.now += 25 * 3600

        let cache = launch()
        let file = try await cache.file(for: hearthVideo)
        _ = try await cache.file(for: hearthVideo)

        XCTAssertEqual(file, first)
        XCTAssertEqual(server.requests.count, 2, "one check, then none for a day")
        XCTAssertEqual(server.requests.last?.etag, "v1", "asked with the version kept")
        XCTAssertEqual(server.downloads.count, 1, "never downloaded again")
    }

    func test_a_changed_file_at_the_same_address_is_downloaded_again() async throws {
        let old = try await launch().file(for: hearthVideo)
        server.publish(hearthVideo.absoluteString, version: "v2")
        clock.now += 25 * 3600

        let file = try await launch().file(for: hearthVideo)

        XCTAssertNotEqual(file, old, "a new name, so a player is never fed new bytes midway")
        XCTAssertEqual(try String(contentsOf: file, encoding: .utf8), "\(hearthVideo.absoluteString) v2")
        XCTAssertFalse(FileManager.default.fileExists(atPath: old.path), "the old version is gone")
    }

    func test_without_the_network_the_copy_kept_plays_on() async throws {
        let old = try await launch().file(for: hearthVideo)
        server.isDown = true
        clock.now += 25 * 3600

        let file = try await launch().file(for: hearthVideo)

        XCTAssertEqual(file, old)
    }

    func test_a_failed_download_without_a_copy_throws() async throws {
        server.isDown = true
        do {
            _ = try await launch().file(for: hearthVideo)
            XCTFail("nothing to play")
        } catch {}
        XCTAssertNil(launch().cachedFile(for: hearthVideo))
    }

    func test_keeping_only_some_files_evicts_the_others_and_leftovers() async throws {
        let cache = launch()
        let video = try await cache.file(for: hearthVideo)
        let sound = try await cache.file(for: hearthSound)
        let leftover = folder.appendingPathComponent("cut-short.part")
        try Data("x".utf8).write(to: leftover)

        cache.keepOnly([hearthVideo])

        XCTAssertTrue(FileManager.default.fileExists(atPath: video.path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: sound.path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: leftover.path))
        XCTAssertNil(launch().cachedFile(for: hearthSound), "forgotten for the next launch too")
    }
}

@MainActor
final class BackgroundVideoDownloadTests: XCTestCase {
    private let defaults = UserDefaults(suiteName: UUID().uuidString)!
    private let folder = newFolder()
    private let server = FakeMediaServer()
    private var list: [BackgroundVideoStore.Video] = []

    override func setUp() async throws {
        list = try Self.videos()
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: folder)
        super.tearDown()
    }

    private static func videos() throws -> [BackgroundVideoStore.Video] {
        let json = """
        {"videos": [
          {"id": 1, "slug": "fireplace-hearth", "title": "Șemineu cu lemne",
           "kind": "fireplace", "video_url": "https://cdn.example.com/hearth.mp4",
           "poster_url": "", "sound_url": "https://cdn.example.com/fire-crackle.m4a",
           "author": "dabatepatvideos", "source_url": ""},
          {"id": 2, "slug": "fireplace-flames", "title": "Flăcări liniștite",
           "kind": "fireplace", "video_url": "https://cdn.example.com/flames.mp4",
           "poster_url": "", "sound_url": "", "author": "Rafael Visentainer",
           "source_url": ""}
        ]}
        """
        return try JSONDecoder().decode(
            BackgroundVideoStore.Envelope.self, from: Data(json.utf8)
        ).videos
    }

    private func launch(retryDelays: [Duration] = [.seconds(60)]) -> BackgroundVideoStore {
        BackgroundVideoStore(
            defaults: defaults,
            fetch: { [unowned self] in self.list },
            cache: MediaFileCache(folder: folder, defaults: defaults, key: "files", fetch: server.fetch),
            retryDelays: retryDelays
        )
    }

    func test_the_files_download_first_with_progress_then_the_fire_has_them() async throws {
        let store = launch()
        await store.refresh()
        XCTAssertEqual(store.files, .idle, "nothing downloads before the fireplace is on")
        XCTAssertNil(store.videoFile)
        var states: [BackgroundVideoStore.FilesState] = []
        let watching = store.$files.sink { states.append($0) }
        defer { watching.cancel() }

        await store.prepareFiles()

        XCTAssertEqual(states.first, .idle)
        XCTAssertEqual(states.dropFirst().first, .downloading(0), "a progress state while it downloads")
        XCTAssertEqual(states.last, .ready)
        XCTAssertEqual(store.files, .ready)
        XCTAssertEqual(store.shown?.slug, "fireplace-hearth")
        XCTAssertTrue(store.videoFile?.isFileURL == true, "played from this Apple TV")
        XCTAssertTrue(store.soundFile?.isFileURL == true)
        XCTAssertEqual(server.downloads, [
            "https://cdn.example.com/hearth.mp4", "https://cdn.example.com/fire-crackle.m4a",
        ])
    }

    func test_at_the_next_launch_the_fire_shows_at_once_from_the_cache() async throws {
        let first = launch()
        await first.refresh()
        await first.prepareFiles()

        let next = launch()
        XCTAssertEqual(next.files, .ready, "before any network")
        XCTAssertEqual(next.videoFile, first.videoFile)
        XCTAssertEqual(next.soundFile, first.soundFile)
        await next.refresh()
        await next.prepareFiles()
        XCTAssertEqual(server.requests.count, 2, "no new download, not even a check")
    }

    func test_another_fireplace_in_the_list_downloads_while_the_old_one_plays_then_replaces_it() async throws {
        let store = launch()
        await store.refresh()
        await store.prepareFiles()
        let oldVideo = try XCTUnwrap(store.videoFile)
        let oldSound = try XCTUnwrap(store.soundFile)

        list = Array(list.dropFirst())
        await store.refresh()
        XCTAssertEqual(store.shown?.slug, "fireplace-hearth", "the old fire plays meanwhile")
        XCTAssertEqual(store.videoFile, oldVideo)
        await store.prepareFiles()

        XCTAssertEqual(store.shown?.slug, "fireplace-flames")
        XCTAssertEqual(store.videoFile?.lastPathComponent.hasSuffix("flames.mp4"), true)
        XCTAssertNil(store.soundFile, "this one has no sound")
        XCTAssertFalse(FileManager.default.fileExists(atPath: oldVideo.path), "old versions evicted")
        XCTAssertFalse(FileManager.default.fileExists(atPath: oldSound.path))
    }

    func test_another_fireplace_while_it_is_off_drops_the_old_files() async throws {
        let first = launch()
        await first.refresh()
        await first.prepareFiles()
        let oldVideo = try XCTUnwrap(first.videoFile)

        list = Array(list.dropFirst())
        let next = launch()
        await next.refresh()

        XCTAssertNil(next.videoFile)
        XCTAssertEqual(next.files, .idle)
        XCTAssertFalse(FileManager.default.fileExists(atPath: oldVideo.path))
        XCTAssertEqual(server.downloads.count, 2, "nothing downloads while it is off")
    }

    func test_a_failed_download_leaves_the_fire_out_and_is_tried_again_later() async throws {
        server.isDown = true
        let store = launch(retryDelays: [.milliseconds(100)])
        await store.refresh()

        await store.prepareFiles()
        XCTAssertEqual(store.files, .failed, "the fire stays out, and says so")
        XCTAssertNil(store.videoFile)

        server.isDown = false
        try await waitUntil { store.files == .ready }
        XCTAssertNotNil(store.videoFile, "a later try brought the files")
        XCTAssertNotNil(store.soundFile)
    }

    func test_lit_with_an_empty_list_it_fails_and_asks_for_the_list_again() async throws {
        let videos = list
        list = []
        let store = launch(retryDelays: [.milliseconds(100)])
        await store.refresh()

        await store.prepareFiles()
        XCTAssertEqual(store.files, .failed, "not \"on\" with no fire to show")

        list = videos
        try await waitUntil { store.files == .ready }
        XCTAssertEqual(store.shown?.slug, "fireplace-hearth", "the list asked for again brought it")
    }

    func test_turned_off_after_a_failure_it_tries_no_more() async throws {
        server.isDown = true
        let store = launch(retryDelays: [.milliseconds(100)])
        await store.refresh()
        await store.prepareFiles()
        let asked = server.requests.count

        store.release()
        server.isDown = false
        try await Task.sleep(for: .milliseconds(400))

        XCTAssertEqual(store.files, .idle)
        XCTAssertEqual(server.requests.count, asked)
    }

    func test_the_button_shows_by_default_and_goes_when_hidden_in_settings() {
        let settings = FireplaceSettings(defaults: defaults)
        let fireplace = Fireplace(settings: settings, videos: launch())
        XCTAssertTrue(fireplace.showsButton, "a fresh install shows it")
        settings.setAvailable(false)
        XCTAssertFalse(fireplace.showsButton)
    }

    func test_nothing_downloads_until_the_button_lights_the_fire() async throws {
        let settings = FireplaceSettings(defaults: defaults)
        let store = launch()
        await store.refresh()
        let fireplace = Fireplace(settings: settings, videos: store)
        await fireplace.refresh()
        try await Task.sleep(for: .milliseconds(100))

        XCTAssertTrue(settings.isAvailable, "the button shows on a fresh install")
        XCTAssertTrue(server.requests.isEmpty, "the fire is out: nothing downloads")
        XCTAssertFalse(fireplace.isShowing)

        settings.toggle()
        try await waitUntil { fireplace.isShowing }
        XCTAssertEqual(server.downloads.count, 2, "its video and sound, at the first press")
    }

    func test_the_fireplace_shows_only_once_its_files_are_here() async throws {
        server.isDown = true
        let settings = FireplaceSettings(defaults: defaults)
        let store = launch(retryDelays: [.milliseconds(100)])
        await store.refresh()
        let fireplace = Fireplace(settings: settings, videos: store)

        settings.toggle()
        try await waitUntil { store.files == .failed }
        XCTAssertFalse(fireplace.isShowing, "no fire without its files")
        XCTAssertNil(fireplace.videoPlayer, "never streamed from the network")

        server.isDown = false
        try await waitUntil { fireplace.isShowing }
        XCTAssertNotNil(fireplace.videoPlayer)
    }

    private func waitUntil(
        _ condition: () -> Bool, timeout: Duration = .seconds(3)
    ) async throws {
        let end = ContinuousClock.now + timeout
        while !condition() {
            if ContinuousClock.now > end { return XCTFail("timed out") }
            try await Task.sleep(for: .milliseconds(20))
        }
    }
}

/// With a stream in the answer: the fire shows from it at once, its sound
/// comes first, then the quality this Apple TV keeps takes over and the
/// video never touches the network again.
@MainActor
final class FireplaceStreamTests: XCTestCase {
    private static let base = "https://cdn.example.com/embers/"
    private static let master = base + "master.m3u8"
    private static let uhd = base + "2160p-hevc.mp4"
    private static let hd = base + "1080p-hevc.mp4"
    private static let sound = base + "fire-crackle.m4a"

    private let defaults = UserDefaults(suiteName: UUID().uuidString)!
    private let folder = newFolder()
    private let server = FakeMediaServer()
    private var list: [BackgroundVideoStore.Video] = []
    private var ability = VideoAbility(outputs4K: true, decodesHEVC: true)

    override func setUp() async throws {
        list = [try Self.embers()]
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: folder)
        super.tearDown()
    }

    private static func embers(stream: String? = nil) throws -> BackgroundVideoStore.Video {
        try decode("""
        {"id": 3, "slug": "fireplace-embers", "title": "Jar și flăcări mici", "kind": "fireplace",
         "video_url": "\(base)1080p-avc.mp4", "hls_url": "\(stream ?? master)",
         "qualities": [
           {"name": "2160p-hevc", "url": "\(uhd)", "height": 2160, "codecs": "hvc1.2.4.L150.B0"},
           {"name": "1080p-hevc", "url": "\(hd)", "height": 1080, "codecs": "hvc1.2.4.L120.B0"},
           {"name": "1080p-avc", "url": "\(base)1080p-avc.mp4", "height": 1080, "codecs": "avc1.640028"}
         ],
         "poster_url": "", "sound_url": "\(sound)", "author": "IslandHopper X", "source_url": ""}
        """)
    }

    /// The same fireplace as an API before the stream sent it.
    private static func embersBeforeTheStream() throws -> BackgroundVideoStore.Video {
        try decode("""
        {"id": 3, "slug": "fireplace-embers", "title": "Jar și flăcări mici", "kind": "fireplace",
         "video_url": "\(base)1080p-avc.mp4", "poster_url": "", "sound_url": "\(sound)",
         "author": "IslandHopper X", "source_url": ""}
        """)
    }

    private static func decode(_ json: String) throws -> BackgroundVideoStore.Video {
        try JSONDecoder().decode(BackgroundVideoStore.Video.self, from: Data(json.utf8))
    }

    private func launch(retryDelays: [Duration] = [.seconds(60)]) -> BackgroundVideoStore {
        BackgroundVideoStore(
            defaults: defaults,
            fetch: { [unowned self] in self.list },
            cache: MediaFileCache(folder: folder, defaults: defaults, key: "files", fetch: server.fetch),
            retryDelays: retryDelays,
            ability: { [unowned self] in self.ability }
        )
    }

    private func filesInCache() throws -> [String] {
        try FileManager.default.contentsOfDirectory(atPath: folder.path)
            .map { String($0.split(separator: "-", maxSplits: 2).last ?? "") }
            .sorted()
    }

    // MARK: - The store

    func test_lit_without_a_copy_the_fire_shows_from_its_stream_before_its_files_arrive() async throws {
        server.hold(Self.uhd)
        let store = launch()
        await store.refresh()
        var states: [BackgroundVideoStore.FilesState] = []
        let watching = store.$files.sink { states.append($0) }
        defer { watching.cancel() }

        let preparing = Task { await store.prepareFiles() }
        try await waitFor { store.soundFile != nil }

        XCTAssertEqual(store.videoStream?.absoluteString, Self.master, "the fire shows at once")
        XCTAssertEqual(store.shown?.slug, "fireplace-embers", "with its videographer's credit")
        XCTAssertNil(store.videoFile)
        XCTAssertEqual(store.files, .streaming(0))
        XCTAssertEqual(server.requests.map(\.url), [Self.sound, Self.uhd],
                       "its sound first, crackling under the stream, then the 4K copy")

        server.release(Self.uhd)
        await preparing.value

        XCTAssertEqual(store.files, .ready)
        XCTAssertNil(store.videoStream, "from now on the video never touches the network")
        XCTAssertEqual(store.videoFile?.lastPathComponent.hasSuffix("2160p-hevc.mp4"), true)
        XCTAssertFalse(states.contains { $0.isDownloading }, "no progress state hides the fire")
        XCTAssertEqual(try filesInCache(), ["2160p-hevc.mp4", "fire-crackle.m4a"])
    }

    func test_a_later_launch_plays_its_copy_without_the_stream_or_the_network() async throws {
        let first = launch()
        await first.refresh()
        await first.prepareFiles()

        let next = launch()
        XCTAssertEqual(next.files, .ready, "before any network")
        XCTAssertEqual(next.videoFile, first.videoFile)
        await next.refresh()
        await next.prepareFiles()

        XCTAssertNil(next.videoStream)
        XCTAssertEqual(server.requests.count, 2, "nothing asked again, not even a check")
    }

    func test_without_a_stream_in_the_answer_the_fire_waits_for_its_files_as_before() async throws {
        list = [try Self.embersBeforeTheStream()]
        let store = launch()
        await store.refresh()
        var streams: [URL?] = []
        var states: [BackgroundVideoStore.FilesState] = []
        let watching = [store.$videoStream.sink { streams.append($0) }, store.$files.sink { states.append($0) }]
        defer { watching.forEach { $0.cancel() } }

        await store.prepareFiles()

        XCTAssertEqual(streams.compactMap { $0 }, [], "never streamed")
        XCTAssertEqual(states.dropFirst().first, .downloading(0))
        XCTAssertEqual(store.files, .ready)
        XCTAssertEqual(server.requests.map(\.url), [Self.base + "1080p-avc.mp4", Self.sound],
                       "its video, then its sound, as before")
    }

    func test_a_stream_that_fails_leaves_the_fire_waiting_for_its_files() async throws {
        server.hold(Self.uhd)
        let store = launch()
        await store.refresh()
        let preparing = Task { await store.prepareFiles() }
        try await waitFor { store.soundFile != nil }

        store.streamFailed(try XCTUnwrap(store.videoStream))

        XCTAssertNil(store.videoStream)
        XCTAssertNil(store.soundFile, "no crackle without its fire")
        XCTAssertNil(store.shown, "nor its credit")
        XCTAssertEqual(store.files, .downloading(0), "the progress, as without a stream")
        server.release(Self.uhd)
        await preparing.value
        XCTAssertEqual(store.files, .ready)
        XCTAssertNotNil(store.soundFile)
    }

    func test_offline_the_fire_fails_as_before_and_is_tried_again_later() async throws {
        server.isDown = true
        let store = launch(retryDelays: [.milliseconds(200)])
        await store.refresh()
        await store.prepareFiles()
        XCTAssertEqual(store.files, .streaming(0), "its download failed; its stream may still show")

        store.streamFailed(try XCTUnwrap(store.videoStream))
        XCTAssertEqual(store.files, .failed, "neither: it says so")

        server.isDown = false
        try await waitFor { store.files == .ready }
        XCTAssertNotNil(store.videoFile, "a later try brought the files")
    }

    func test_turned_off_while_streaming_the_stream_stops() async throws {
        server.hold(Self.uhd)
        let store = launch()
        await store.refresh()
        let preparing = Task { await store.prepareFiles() }
        try await waitFor { store.videoStream != nil }

        store.release()

        XCTAssertNil(store.videoStream)
        XCTAssertEqual(store.files, .idle)
        server.release(Self.uhd)
        await preparing.value
    }

    /// A TV switched from 4K to 1080p: its 4K copy plays on (a copy here
    /// beats the stream) until the 1080p one is here, then goes.
    func test_a_tv_that_changes_from_4k_to_1080p_ends_with_only_the_new_quality() async throws {
        let first = launch()
        await first.refresh()
        await first.prepareFiles()
        let copy4K = try XCTUnwrap(first.videoFile)

        ability = VideoAbility(outputs4K: false, decodesHEVC: true)
        let next = launch()
        XCTAssertEqual(next.videoFile, copy4K, "the copy here plays on")
        var streams: [URL?] = []
        let watching = next.$videoStream.sink { streams.append($0) }
        defer { watching.cancel() }
        await next.refresh()
        await next.prepareFiles()

        XCTAssertEqual(streams.compactMap { $0 }, [], "never streamed")
        XCTAssertEqual(next.videoFile?.lastPathComponent.hasSuffix("1080p-hevc.mp4"), true)
        XCTAssertFalse(FileManager.default.fileExists(atPath: copy4K.path), "the 4K copy goes")
        XCTAssertEqual(try filesInCache(), ["1080p-hevc.mp4", "fire-crackle.m4a"])
    }

    /// The app before the stream kept `video_url`: it plays until the
    /// quality this one keeps is here.
    func test_the_copy_an_older_app_kept_plays_until_the_kept_quality_is_here() async throws {
        list = [try Self.embersBeforeTheStream()]
        let older = launch()
        await older.refresh()
        await older.prepareFiles()
        let olderCopy = try XCTUnwrap(older.videoFile)

        list = [try Self.embers()]
        let next = launch()
        await next.refresh()
        XCTAssertEqual(next.videoFile, olderCopy)
        XCTAssertNil(next.videoStream)
        XCTAssertTrue(FileManager.default.fileExists(atPath: olderCopy.path), "kept until the new one is here")

        await next.prepareFiles()

        XCTAssertEqual(next.videoFile?.lastPathComponent.hasSuffix("2160p-hevc.mp4"), true)
        XCTAssertEqual(try filesInCache(), ["2160p-hevc.mp4", "fire-crackle.m4a"])
    }

    // MARK: - The fire

    func test_the_fire_shows_from_its_stream_then_its_copy_follows_on_the_same_player() async throws {
        let stream = try await TestClips.make("stream", gray: 60)
        list = [try Self.embers(stream: stream.absoluteString)]
        server.serve(Self.uhd, from: try await TestClips.make("copy", gray: 200))
        server.hold(Self.uhd)
        let settings = FireplaceSettings(defaults: defaults)
        let store = launch()
        await store.refresh()
        let fireplace = Fireplace(settings: settings, videos: store)

        settings.toggle()
        try await waitFor { fireplace.isShowing }
        let player = try XCTUnwrap(fireplace.videoPlayer)
        XCTAssertEqual(playing(player), stream, "the fire shows before its files are here")
        try await waitFor { player.timeControlStatus == .playing }

        server.release(Self.uhd)
        try await waitFor { store.videoFile != nil }
        let copy = try XCTUnwrap(store.videoFile)
        try await waitFor(timeout: .seconds(4)) { playing(player) == copy }

        XCTAssertTrue(fireplace.videoPlayer === player, "the same player and picture: nothing blinks")
        XCTAssertTrue(fireplace.isShowing)
    }

    func test_a_stream_that_cannot_load_gives_way_to_the_fire_from_its_files() async throws {
        list = [try Self.embers(stream: "http://127.0.0.1:9/master.m3u8")]
        server.serve(Self.uhd, from: try await TestClips.make("copy", gray: 200))
        server.hold(Self.uhd)
        let settings = FireplaceSettings(defaults: defaults)
        let store = launch()
        await store.refresh()
        let fireplace = Fireplace(settings: settings, videos: store)

        settings.toggle()
        try await waitFor { store.files.isDownloading }
        XCTAssertNil(store.videoStream)
        XCTAssertFalse(fireplace.isShowing, "no fire until its files are here")

        server.release(Self.uhd)
        try await waitFor { fireplace.isShowing }
        XCTAssertEqual(playing(fireplace.videoPlayer), store.videoFile)
    }
}

/// The fire's loop: a new video follows the turn on screen on the same
/// player, or starts at once off screen; a stream that cannot load says so.
@MainActor
final class VideoLoopTests: XCTestCase {
    func test_a_new_video_follows_the_turn_that_plays_on_the_same_player() async throws {
        let first = try await TestClips.make("first", seconds: 2, gray: 40)
        let second = try await TestClips.make("second", seconds: 2, gray: 200)
        let loop = VideoLoop()
        loop.play(first, afterTurn: false)
        let player = try XCTUnwrap(loop.player)
        player.play()
        try await waitFor {
            player.timeControlStatus == .playing && (0.3...1.0).contains(player.currentTime().seconds)
        }
        let left = 2 - player.currentTime().seconds
        let asked = ContinuousClock.now

        loop.play(second, afterTurn: true)
        XCTAssertTrue(loop.player === player)
        XCTAssertEqual(loop.nextVideo, second)
        XCTAssertEqual(playing(player), first, "the turn plays on")
        try await waitFor(timeout: .seconds(4)) { loop.video == second }

        let waited = (ContinuousClock.now - asked) / .seconds(1)
        XCTAssertGreaterThan(waited, left - 0.3, "at the end of the turn, not at once")
        XCTAssertLessThan(waited, left + 0.8, "the next turn is already the new video's")
        XCTAssertTrue(loop.player === player, "the same player: the picture never goes blank")
        XCTAssertEqual(playing(player), second)
        try await Task.sleep(for: .milliseconds(2500))
        XCTAssertEqual(playing(player), second, "and it loops")
    }

    func test_off_screen_or_paused_a_new_video_starts_at_once() async throws {
        let first = try await TestClips.make("first", gray: 40)
        let second = try await TestClips.make("second", gray: 200)
        let loop = VideoLoop()
        loop.play(first, afterTurn: false)
        let player = loop.player

        loop.play(second, afterTurn: false)
        XCTAssertFalse(loop.player === player)
        XCTAssertEqual(loop.video, second)

        let paused = loop.player
        loop.play(first, afterTurn: true)
        XCTAssertFalse(loop.player === paused, "a paused turn never ends: no waiting for it")
        XCTAssertNil(loop.nextVideo)

        loop.play(nil, afterTurn: true)
        XCTAssertNil(loop.player)
    }

    /// The stream bridges until the copy is here: every turn of it at most
    /// 1080p, leaving the copy's download the bandwidth; the copy whole.
    func test_the_stream_is_capped_at_1080p_and_its_copy_is_not() async throws {
        let origin = try await FakeOrigin.start()
        defer { origin.close() }
        origin.handler = { FakeOrigin.playableStream($0) }
        let copy = try await TestClips.make("copy", gray: 200)
        let loop = VideoLoop()

        loop.play(origin.url("/embers/master.m3u8"), afterTurn: false)
        let streaming = try XCTUnwrap(loop.player)
        // Each turn the looper queues, not only the item it copies them from.
        try await waitFor(timeout: .seconds(5)) {
            !streaming.items().isEmpty && streaming.items().allSatisfy {
                $0.preferredMaximumResolution == CGSize(width: 1920, height: 1080)
            }
        }

        loop.play(copy, afterTurn: false)
        let fromCopy = try XCTUnwrap(loop.player)
        try await waitFor { !fromCopy.items().isEmpty }
        try await Task.sleep(for: .milliseconds(200))
        XCTAssertTrue(fromCopy.items().allSatisfy { $0.preferredMaximumResolution == .zero })
    }

    func test_a_stream_that_cannot_load_says_so() async throws {
        let stream = URL(string: "http://127.0.0.1:9/master.m3u8")!
        var failed: URL?
        let loop = VideoLoop()
        loop.onFailure = { failed = $0 }

        loop.play(stream, afterTurn: false)

        try await waitFor { failed != nil }
        XCTAssertEqual(failed, stream)
    }

    /// Off by default (it needs the network): RC_NETWORK_TESTS=1 (or
    /// TEST_RUNNER_RC_NETWORK_TESTS=1 for xcodebuild) checks that this
    /// Apple TV plays the CDN's stream. A stream without sound moves only
    /// while its picture is drawn somewhere: a layer in the app, a video
    /// output here.
    func test_the_cdn_stream_plays() async throws {
        try XCTSkipUnless(ProcessInfo.processInfo.environment["RC_NETWORK_TESTS"] != nil)
        let url = URL(string: "https://fsn1.your-objectstorage.com/radiocrestin-admin-public/public/background-videos/fireplace-embers/37941143ed/master.m3u8")!
        let item = AVPlayerItem(url: url)
        let (playable, duration) = try await item.asset.load(.isPlayable, .duration)
        XCTAssertTrue(playable)
        XCTAssertEqual(duration.seconds, 64.44, accuracy: 0.1)
        item.add(AVPlayerItemVideoOutput(pixelBufferAttributes: nil))
        let player = AVPlayer(playerItem: item)
        player.isMuted = true
        player.play()
        try await waitFor(timeout: .seconds(20)) { player.currentTime().seconds > 1 }
        player.pause()
    }
}

/// What the menu's fireplace row and Settings say while the files
/// download or after they failed.
@MainActor
final class FireplaceDownloadNamesTests: XCTestCase {
    func test_the_menu_row_says_how_far_the_download_is_or_that_it_failed() {
        XCTAssertEqual(FireplaceMenuRow.detail(isOn: true, files: .downloading(0.42)), "Se descarcă · 42%")
        XCTAssertEqual(FireplaceMenuRow.detail(isOn: true, files: .failed), "Nu s-a descărcat")
        XCTAssertNil(FireplaceMenuRow.detail(isOn: true, files: .ready))
        XCTAssertNil(FireplaceMenuRow.detail(isOn: false, files: .failed))
    }

    func test_settings_says_the_same() {
        let state = SettingsView.fireplaceState
        XCTAssertEqual(state(true, true, .downloading(0.4)), "Se descarcă · 40%")
        XCTAssertEqual(state(true, true, .failed), "Nu s-a descărcat")
        XCTAssertNil(state(true, true, .ready), "simply burning: its sound level")
        XCTAssertEqual(state(true, false, .idle), "Oprit", "a fresh install: shown, the fire out")
        XCTAssertEqual(state(false, true, .ready), "Ascuns")
    }

    /// From its stream the fire burns already: lit, as once its files are
    /// here; Settings' footer says how far its copy is.
    func test_while_the_stream_shows_the_fire_is_said_to_burn() {
        XCTAssertNil(FireplaceMenuRow.detail(isOn: true, files: .streaming(0.42)))
        XCTAssertEqual(FireplaceMenuRow.title(isOn: true, files: .streaming(0.42)), "Oprește șemineul")
        XCTAssertTrue(BackgroundVideoStore.FilesState.streaming(0.42).showsFire)
        XCTAssertFalse(BackgroundVideoStore.FilesState.streaming(0.42).isDownloading, "no spinner")
        XCTAssertNil(SettingsView.fireplaceState(isShown: true, isOn: true, files: .streaming(0.42)),
                     "burning: its sound level")
        XCTAssertEqual(
            SettingsView.streamingFooter(0.42),
            "Focul vine acum de pe internet și se păstrează pe Apple TV (42%), apoi pornește de aici, fără internet."
        )
    }
}
