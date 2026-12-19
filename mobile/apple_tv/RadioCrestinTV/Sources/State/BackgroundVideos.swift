import Foundation

/// The looping background videos (`/api/v1/background-videos/`): the
/// fireplace, the list's first video of kind "fireplace", with its sound.
///
/// The list is kept for the next launch. The fireplace's video and sound
/// are downloaded first, into the caches folder (`MediaFileCache`), and the
/// fire shows only once both are there: it is never streamed (a loop
/// played from the network fetched its 15 MB again at every turn). A
/// download that fails leaves the fire out, says so (`files`), and is tried
/// again later.
@MainActor
final class BackgroundVideoStore: ObservableObject {
    struct Video: Codable, Equatable {
        let id: Int
        let slug: String
        let title: String
        /// "fireplace", "rain", "snow", …
        let kind: String
        let videoURL: String
        let posterURL: String?
        let soundURL: String?
        let author: String?
        let sourceURL: String?

        enum CodingKeys: String, CodingKey {
            case id, slug, title, kind, author
            case videoURL = "video_url"
            case posterURL = "poster_url"
            case soundURL = "sound_url"
            case sourceURL = "source_url"
        }

        /// The API sends "" for a video without a poster or a sound.
        var poster: URL? { Self.url(posterURL) }
        var sound: URL? { Self.url(soundURL) }
        var video: URL? { Self.url(videoURL) }

        /// Its files: the video, then its sound if it has one.
        var files: [URL] { [video, sound].compactMap { $0 } }

        /// Where it was found, for its credit: "Pexels", "Pixabay".
        var sourceName: String? {
            guard let host = Self.url(sourceURL)?.host?.lowercased() else { return nil }
            return ["Pexels", "Pixabay", "Mixkit"].first { host.contains($0.lowercased()) }
        }

        private static func url(_ string: String?) -> URL? {
            guard let string, !string.isEmpty else { return nil }
            return URL(string: string)
        }
    }

    /// Where the fire's files are, for the corner button and Settings.
    enum FilesState: Equatable {
        /// Not asked for (the fireplace is off in Settings), or no fire.
        case idle
        /// On their way, 0…1; the fire shows once they are here.
        case downloading(Double)
        /// Here: the fire plays from this Apple TV.
        case ready
        /// The last download failed and no copy is here: the fire stays
        /// out until a later try (`retryDelays`) or a press brings them.
        case failed
    }

    /// The fireplace the list offers, nil until a list with one loads.
    @Published private(set) var fireplace: Video?
    /// The fireplace whose files play now: the one before, while a new one
    /// the list offers downloads.
    @Published private(set) var shown: Video?
    /// The shown fire's video on this Apple TV.
    @Published private(set) var videoFile: URL?
    /// The shown fire's sound on this Apple TV; nil for one without.
    @Published private(set) var soundFile: URL?
    @Published private(set) var files: FilesState = .idle

    private let defaults: UserDefaults
    private let fetch: () async throws -> [Video]
    private let cache: MediaFileCache
    private let retryDelays: [Duration]
    private var isWanted = false
    private var preparing: Task<Void, Never>?
    private var retry: Task<Void, Never>?
    private var failures = 0

    init(
        defaults: UserDefaults = .standard,
        fetch: (() async throws -> [Video])? = nil,
        cache: MediaFileCache? = nil,
        retryDelays: [Duration] = [.seconds(30), .seconds(120), .seconds(600), .seconds(1800)]
    ) {
        self.defaults = defaults
        self.fetch = fetch ?? Self.fetchFromAPI
        self.cache = cache ?? MediaFileCache(
            folder: FileManager.default
                .urls(for: .cachesDirectory, in: .userDomainMask)[0]
                .appendingPathComponent("BackgroundVideos", isDirectory: true),
            defaults: defaults,
            key: Self.filesKey
        )
        self.retryDelays = retryDelays
        if let data = defaults.data(forKey: Self.listKey),
           let saved = try? JSONDecoder().decode([Video].self, from: data) {
            fireplace = Self.firstFireplace(in: saved)
        }
        showCachedFiles()
    }

    /// Loads the list, keeping the saved one when the API does not answer.
    /// A new fireplace shows at once if its files are here; else, while
    /// the fireplace is on, the old one plays until `prepareFiles` brings
    /// the new one's, and while it is off the old files go.
    func refresh() async {
        guard let fresh = try? await fetch() else { return }
        if let data = try? JSONEncoder().encode(fresh) {
            defaults.set(data, forKey: Self.listKey)
        }
        let first = Self.firstFireplace(in: fresh)
        guard first != fireplace else { return }
        fireplace = first
        if showCachedFiles() || !isWanted {
            cache.keepOnly(first?.files ?? [])
            if !isWanted, shown != first { show(nil) }
        }
    }

    /// Brings the fireplace's files: from the cache, or downloaded first.
    /// One run at a time; a call meanwhile waits for it.
    func prepareFiles() async {
        isWanted = true
        retry?.cancel()
        if let running = preparing {
            await running.value
            // The run waited for brought what the list offers now.
            if shown == fireplace, files == .ready { return }
            if let another = preparing { return await another.value }
        }
        let task = Task { await bringFiles() }
        preparing = task
        await task.value
        if preparing == task { preparing = nil }
    }

    /// The fireplace was turned off: no more downloads or retries. The
    /// files stay for the next time it is turned on.
    func release() {
        isWanted = false
        retry?.cancel()
        if files != .ready { files = .idle }
    }

    /// The list's first fireplace: the editor's order.
    static func firstFireplace(in videos: [Video]) -> Video? {
        videos.first { $0.kind == "fireplace" && $0.video != nil }
    }

    // MARK: - Files

    private func bringFiles() async {
        // Lit without a fireplace in the list: the list asked for again
        // (an empty one may have been a moment's, as between a deploy's
        // migration and its seed); still none, a failed download, tried
        // again later, never a fire said to burn that does not show.
        if fireplace == nil { await refresh() }
        guard let fireplace else {
            files = .failed
            scheduleRetry()
            return
        }
        // The progress shows only while no fire is here to show.
        let showsProgress = videoFile == nil
        if showsProgress { files = .downloading(0) }
        let remotes = fireplace.files
        do {
            var local: [URL] = []
            for (index, remote) in remotes.enumerated() {
                local.append(try await cache.file(for: remote) { fraction in
                    let total = (Double(index) + fraction) / Double(remotes.count)
                    Task { @MainActor [weak self] in self?.reportProgress(total) }
                })
            }
            guard self.fireplace == fireplace else { return }
            show(fireplace, files: local)
            cache.keepOnly(remotes)
            failures = 0
        } catch {
            if videoFile == nil { files = .failed }
            scheduleRetry()
        }
    }

    private func reportProgress(_ total: Double) {
        guard case .downloading = files else { return }
        files = .downloading(total)
    }

    private func scheduleRetry() {
        guard isWanted, !retryDelays.isEmpty else { return }
        let delay = retryDelays[min(failures, retryDelays.count - 1)]
        failures += 1
        retry = Task { [weak self] in
            try? await Task.sleep(for: delay)
            guard !Task.isCancelled, let self, self.isWanted else { return }
            self.retry = nil
            await self.prepareFiles()
        }
    }

    /// Shows the fireplace's files kept from before, if both are here.
    @discardableResult
    private func showCachedFiles() -> Bool {
        guard let fireplace else { return false }
        let local = fireplace.files.compactMap(cache.cachedFile(for:))
        guard local.count == fireplace.files.count else { return false }
        show(fireplace, files: local)
        return true
    }

    private func show(_ video: Video?, files local: [URL] = []) {
        shown = video
        videoFile = video == nil ? nil : local.first
        soundFile = video?.sound == nil ? nil : local.last
        files = video == nil ? .idle : .ready
    }

    // MARK: - Network

    private static let listKey = "tv.backgroundVideos"
    private static let filesKey = "tv.backgroundVideos.files"

    struct Envelope: Decodable {
        let videos: [Video]
    }

    /// Every cache keeps the list an hour; the hour in the address starts
    /// a new copy each hour.
    private static func fetchFromAPI() async throws -> [Video] {
        let hour = roundedTimestamp(step: 3600)
        guard let url = URL(
            string: "\(API.base)/background-videos/?timestamp=\(hour)"
        ) else {
            throw APIError.invalidURL
        }
        return try await RestClient().get(url, as: Envelope.self).videos
    }
}
