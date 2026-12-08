import Foundation
import UIKit
import VideoToolbox

/// The looping background videos (`/api/v1/background-videos/`): the
/// fireplace, the list's first video of kind "fireplace", with its sound.
///
/// The list is kept for the next launch. The fireplace's video and sound
/// are kept on this Apple TV, in the caches folder (`MediaFileCache`), and
/// the fire plays from there: a loop played from the network downloads its
/// whole video again at every turn. The first time, the fire shows at once
/// from its stream (`videoStream`) while its sound, then the quality of its
/// video this Apple TV keeps (`Quality.kept`), download; `Fireplace` moves
/// to the copy at the end of a turn. From an API without the stream, the
/// fire shows once both files are here. A download that fails leaves the
/// fire out (or on its stream), says so (`files`), and is tried again later.
@MainActor
final class BackgroundVideoStore: ObservableObject {
    struct Video: Codable, Equatable {
        let id: Int
        let slug: String
        let title: String
        /// "fireplace", "rain", "snow", …
        let kind: String
        /// A 1080p H.264 file that every app version loops.
        let videoURL: String
        /// The HLS master playlist of its qualities. This and `qualities`
        /// are nil in an answer (or a list saved) from before the stream.
        let hlsURL: String?
        /// Best first.
        let qualities: [Quality]?
        let posterURL: String?
        let soundURL: String?
        let author: String?
        let sourceURL: String?

        enum CodingKeys: String, CodingKey {
            case id, slug, title, kind, author, qualities
            case videoURL = "video_url"
            case hlsURL = "hls_url"
            case posterURL = "poster_url"
            case soundURL = "sound_url"
            case sourceURL = "source_url"
        }

        /// The API sends "" for a video without a poster or a sound.
        var poster: URL? { Self.url(posterURL) }
        var sound: URL? { Self.url(soundURL) }
        var video: URL? { Self.url(videoURL) }
        var stream: URL? { Self.url(hlsURL) }

        /// The copy of its video this Apple TV keeps: the quality it plays
        /// best, else `video_url`.
        func keptVideo(for ability: VideoAbility) -> URL? {
            Quality.kept(in: qualities ?? [], for: ability).flatMap { Self.url($0.url) } ?? video
        }

        /// Every copy of its video: its qualities, then `video_url`.
        var videoCopies: [URL] {
            (qualities ?? []).compactMap { Self.url($0.url) } + [video].compactMap { $0 }
        }

        /// Where it was found, for its credit: "Pexels", "Pixabay".
        var sourceName: String? {
            guard let host = Self.url(sourceURL)?.host?.lowercased() else { return nil }
            return ["Pexels", "Pixabay", "Mixkit"].first { host.contains($0.lowercased()) }
        }

        static func url(_ string: String?) -> URL? {
            guard let string, !string.isEmpty else { return nil }
            return URL(string: string)
        }
    }

    /// One quality of a video: a fragmented MP4 that loops on its own, and
    /// that its stream reads by byte ranges.
    struct Quality: Codable, Equatable {
        /// "2160p-hevc", "1080p-hevc", "1080p-avc", "720p-avc".
        let name: String?
        let url: String?
        let height: Int?
        /// Its RFC 6381 codec: "hvc1.2.4.L150.B0", "avc1.640028".
        let codecs: String?

        enum Family { case hevc, h264 }

        /// From its codec, else from its name.
        var family: Family? {
            let codec = (codecs ?? name ?? "").lowercased()
            if codec.hasPrefix("hvc1") || codec.hasPrefix("hev1") || codec.hasSuffix("hevc") {
                return .hevc
            }
            if codec.hasPrefix("avc1") || codec.hasPrefix("avc3") || codec.hasSuffix("avc") {
                return .h264
            }
            return nil
        }

        /// The quality this Apple TV keeps: 4K HEVC when it sends 4K to the
        /// TV and decodes HEVC in hardware, else 1080p HEVC when it decodes
        /// HEVC, else 1080p H.264, else the first H.264 one. A name missing
        /// from the list is looked for by its height and codec.
        static func kept(in qualities: [Quality], for ability: VideoAbility) -> Quality? {
            let playable = qualities.filter { Video.url($0.url) != nil }
            for wanted in ladder(for: ability) {
                let match = playable.first { $0.name == wanted.name }
                    ?? playable.first { $0.height == wanted.height && $0.family == wanted.family }
                if let match { return match }
            }
            return playable.first { $0.family == .h264 }
        }

        private static func ladder(
            for ability: VideoAbility
        ) -> [(name: String, height: Int, family: Family)] {
            var ladder: [(name: String, height: Int, family: Family)] = []
            if ability.outputs4K && ability.decodesHEVC { ladder.append(("2160p-hevc", 2160, .hevc)) }
            if ability.decodesHEVC { ladder.append(("1080p-hevc", 1080, .hevc)) }
            ladder.append(("1080p-avc", 1080, .h264))
            return ladder
        }
    }

    /// Where the fire's files are, for the corner button and Settings.
    enum FilesState: Equatable {
        /// Not asked for (the fireplace is off in Settings), or no fire.
        case idle
        /// On their way, 0…1; the fire shows once they are here.
        case downloading(Double)
        /// The fire shows from its stream while the copy it keeps
        /// downloads, 0…1.
        case streaming(Double)
        /// Here: the fire plays from this Apple TV.
        case ready
        /// The last download failed and no copy is here: the fire stays
        /// out until a later try (`retryDelays`) or a press brings them.
        case failed
    }

    /// The fireplace the list offers, nil until a list with one loads.
    @Published private(set) var fireplace: Video?
    /// The fireplace that plays now, from its files or its stream: the one
    /// before, while a new one the list offers downloads.
    @Published private(set) var shown: Video?
    /// The shown fire's video on this Apple TV.
    @Published private(set) var videoFile: URL?
    /// The fire's stream while no copy of its video is here: the fire shows
    /// from it at once, until its copy is here.
    @Published private(set) var videoStream: URL?
    /// The shown fire's sound on this Apple TV; nil for one without.
    @Published private(set) var soundFile: URL?
    @Published private(set) var files: FilesState = .idle

    private let defaults: UserDefaults
    private let fetch: () async throws -> [Video]
    private let cache: MediaFileCache
    private let retryDelays: [Duration]
    /// Asked each time: the TV's output can change from 4K to 1080p.
    private let ability: @MainActor () -> VideoAbility
    /// The address of the shown copy of the video: the kept quality, or
    /// another kept from before until that one is here.
    private var shownVideo: URL?
    private var isWanted = false
    private var preparing: Task<Void, Never>?
    private var retry: Task<Void, Never>?
    private var failures = 0

    init(
        defaults: UserDefaults = .standard,
        fetch: (() async throws -> [Video])? = nil,
        cache: MediaFileCache? = nil,
        retryDelays: [Duration] = [.seconds(30), .seconds(120), .seconds(600), .seconds(1800)],
        ability: @escaping @MainActor () -> VideoAbility = VideoAbility.current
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
        self.ability = ability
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
            if !isWanted, shown != first { show(nil) }
            cache.keepOnly((first.map(keptFiles) ?? []) + [shownVideo].compactMap { $0 })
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
            if showsKeptFiles { return }
            if let another = preparing, another != running { return await another.value }
        }
        let task = Task { await bringFiles() }
        preparing = task
        await task.value
        if preparing == task { preparing = nil }
    }

    /// The fireplace was turned off: no more downloads, retries or stream.
    /// The files stay for the next time it is turned on.
    func release() {
        isWanted = false
        retry?.cancel()
        endStream()
        if files != .ready { files = .idle }
    }

    /// The fire's stream failed (offline, its server down): the fire waits
    /// for its files, as from an API without a stream.
    func streamFailed(_ stream: URL) {
        guard videoStream == stream else { return }
        endStream()
        guard case let .streaming(progress) = files else { return }
        files = preparing == nil ? .failed : .downloading(progress)
    }

    /// Without a copy here, no fire plays once its stream ends: neither
    /// its credit nor its crackle stays.
    private func endStream() {
        videoStream = nil
        guard videoFile == nil else { return }
        shown = nil
        soundFile = nil
    }

    /// The list's first fireplace: the editor's order.
    static func firstFireplace(in videos: [Video]) -> Video? {
        videos.first { $0.kind == "fireplace" && $0.video != nil }
    }

    // MARK: - Files

    /// The files of `video` this Apple TV keeps: its video in the quality
    /// it plays best, then its sound if it has one.
    private func keptFiles(of video: Video) -> [URL] {
        [video.keptVideo(for: ability()), video.sound].compactMap { $0 }
    }

    /// The fire plays the list's fireplace from the copy it keeps.
    private var showsKeptFiles: Bool {
        guard let fireplace, shown == fireplace, files == .ready else { return false }
        return shownVideo == fireplace.keptVideo(for: ability())
    }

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
        let remotes = keptFiles(of: fireplace)
        if videoFile == nil {
            // No fire here to show: its stream shows at once (with its
            // credit), else the progress until its files are here.
            videoStream = fireplace.stream
            if videoStream != nil { shown = fireplace }
            files = videoStream == nil ? .downloading(0) : .streaming(0)
        }
        do {
            let local = try await download(remotes, soundFirst: videoStream != nil)
            guard self.fireplace == fireplace else { return }
            show(fireplace, files: local, from: remotes.first)
            // An older copy may finish its turn on screen: a file removed
            // while it plays still plays to its end.
            cache.keepOnly(remotes)
            failures = 0
        } catch {
            if videoFile == nil, videoStream == nil { files = .failed }
            scheduleRetry()
        }
    }

    /// Brings `remotes` (the video, then the sound) into the cache. While
    /// the stream shows, the sound comes first and crackles under it at
    /// once; it is a fiftieth of the video, whose share alone is then the
    /// progress. Otherwise each file is an equal share.
    private func download(_ remotes: [URL], soundFirst: Bool) async throws -> [URL] {
        guard soundFirst, remotes.count == 2 else {
            var local: [URL] = []
            for (index, remote) in remotes.enumerated() {
                local.append(try await cache.file(for: remote) { fraction in
                    let total = (Double(index) + fraction) / Double(remotes.count)
                    Task { @MainActor [weak self] in self?.reportProgress(total) }
                })
            }
            return local
        }
        let sound = try await cache.file(for: remotes[1])
        if videoStream != nil { soundFile = sound }
        let video = try await cache.file(for: remotes[0]) { fraction in
            Task { @MainActor [weak self] in self?.reportProgress(fraction) }
        }
        return [video, sound]
    }

    private func reportProgress(_ total: Double) {
        switch files {
        case .downloading: files = .downloading(total)
        case .streaming: files = .streaming(total)
        case .idle, .ready, .failed: break
        }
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

    /// Shows the fireplace's files kept from before, if a copy of its video
    /// and its sound are here: the quality it keeps first, else another
    /// (the app before this one kept `video_url`; a TV whose output
    /// changed keeps the other quality until the new one is here).
    @discardableResult
    private func showCachedFiles() -> Bool {
        guard let fireplace, let video = cachedVideo(of: fireplace) else { return false }
        let sound = fireplace.sound.flatMap(cache.cachedFile(for:))
        guard fireplace.sound == nil || sound != nil else { return false }
        show(fireplace, files: [video.file] + [sound].compactMap { $0 }, from: video.remote)
        return true
    }

    private func cachedVideo(of video: Video) -> (remote: URL, file: URL)? {
        let copies = [video.keptVideo(for: ability())].compactMap { $0 } + video.videoCopies
        for remote in copies {
            if let file = cache.cachedFile(for: remote) { return (remote, file) }
        }
        return nil
    }

    private func show(_ video: Video?, files local: [URL] = [], from remote: URL? = nil) {
        shown = video
        shownVideo = video == nil ? nil : remote
        videoFile = video == nil ? nil : local.first
        // After the copy: the fire never goes out between the two.
        videoStream = nil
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

/// What this Apple TV shows and decodes best, for the quality of the fire
/// it keeps.
struct VideoAbility: Equatable {
    /// It sends 4K to the TV: tvOS gives the screen the output's size.
    var outputs4K: Bool
    /// It decodes HEVC in hardware: every Apple TV 4K, not the Apple TV HD.
    var decodesHEVC: Bool

    @MainActor
    static func current() -> VideoAbility {
        let screen = UIApplication.shared.connectedScenes
            .compactMap { ($0 as? UIWindowScene)?.screen }
            .first
        let size = screen?.nativeBounds.size ?? .zero
        return VideoAbility(
            outputs4K: max(size.width, size.height) >= 3840,
            decodesHEVC: VTIsHardwareDecodeSupported(kCMVideoCodecType_HEVC)
        )
    }
}
