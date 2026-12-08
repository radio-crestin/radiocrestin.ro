import XCTest
@testable import RadioCrestinTV

/// The fireplace's files: downloaded first into the caches folder, kept
/// across launches, checked against the server once a day, replaced when
/// they change, and a failed download that leaves the fire out and is
/// tried again later.

/// A server for the files: each address has a version (its ETag); it
/// answers 304 to the version asked for, and fails while `isDown`.
private final class FakeMediaServer: @unchecked Sendable {
    private let lock = NSLock()
    private var versions: [String: String] = [:]
    private var down = false
    private var asked: [(url: String, etag: String?)] = []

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
        let current = self.version(of: url)
        if isDown { throw URLError(.notConnectedToInternet) }
        if etag == current { return .notModified }
        progress(0.5)
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let bytes = Data("\(url) \(current)".utf8)
        try bytes.write(to: file)
        progress(1)
        return .file(file, etag: current, length: Int64(bytes.count))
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
}
