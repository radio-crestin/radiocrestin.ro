import Foundation

/// The looping background videos (`/api/v1/background-videos/`): the
/// fireplace, the list's first video of kind "fireplace", with its sound.
///
/// The list is kept for the next launch. The fireplace's video and sound
/// are downloaded once into the caches folder and played from there: a
/// loop played from the network fetched its 15 MB again at every turn.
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

    /// The fireplace shown, nil until a list with one loads.
    @Published private(set) var fireplace: Video?
    /// Its video on this Apple TV, once downloaded.
    @Published private(set) var videoFile: URL?
    /// Its sound on this Apple TV, once downloaded; nil for a video
    /// without one.
    @Published private(set) var soundFile: URL?

    typealias Download = (URL) async throws -> URL

    private let defaults: UserDefaults
    private let fetch: () async throws -> [Video]
    private let download: Download
    private let folder: URL
    private var preparing: Task<Void, Never>?

    init(
        defaults: UserDefaults = .standard,
        fetch: (() async throws -> [Video])? = nil,
        download: Download? = nil,
        folder: URL? = nil
    ) {
        self.defaults = defaults
        self.fetch = fetch ?? Self.fetchFromAPI
        self.download = download ?? Self.downloadToTemporaryFile
        self.folder = folder ?? FileManager.default
            .urls(for: .cachesDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("BackgroundVideos", isDirectory: true)
        if let data = defaults.data(forKey: Self.cacheKey),
           let saved = try? JSONDecoder().decode([Video].self, from: data) {
            fireplace = Self.firstFireplace(in: saved)
        }
        adoptFilesOnDisk()
    }

    /// Loads the list, keeping the saved one when the API does not answer.
    func refresh() async {
        guard let fresh = try? await fetch() else { return }
        if let data = try? JSONEncoder().encode(fresh) {
            defaults.set(data, forKey: Self.cacheKey)
        }
        let first = Self.firstFireplace(in: fresh)
        guard first != fireplace else { return }
        fireplace = first
        adoptFilesOnDisk()
    }

    /// Downloads the fireplace's video and sound unless they are here
    /// already. One download at a time; a call meanwhile waits for it.
    func prepareFiles() async {
        if let preparing { return await preparing.value }
        let task = Task { await downloadMissingFiles() }
        preparing = task
        await task.value
        preparing = nil
    }

    /// The list's first fireplace: the editor's order.
    static func firstFireplace(in videos: [Video]) -> Video? {
        videos.first { $0.kind == "fireplace" && $0.video != nil }
    }

    // MARK: - Files

    private func downloadMissingFiles() async {
        guard let fireplace else { return }
        if videoFile == nil, let remote = fireplace.video {
            videoFile = await store(remote)
        }
        if soundFile == nil, let remote = fireplace.sound {
            soundFile = await store(remote)
        }
        removeOtherFiles()
    }

    private func store(_ remote: URL) async -> URL? {
        let target = localFile(for: remote)
        do {
            let downloaded = try await download(remote)
            try FileManager.default.createDirectory(
                at: folder, withIntermediateDirectories: true
            )
            try? FileManager.default.removeItem(at: target)
            try FileManager.default.moveItem(at: downloaded, to: target)
            return target
        } catch {
            return nil
        }
    }

    /// The files of the current fireplace already downloaded.
    private func adoptFilesOnDisk() {
        videoFile = fireplace?.video.map(localFile(for:)).flatMap(existing)
        soundFile = fireplace?.sound.map(localFile(for:)).flatMap(existing)
    }

    private func existing(_ file: URL) -> URL? {
        FileManager.default.fileExists(atPath: file.path) ? file : nil
    }

    /// Another fireplace's files, or an older copy of this one's.
    private func removeOtherFiles() {
        let kept = Set([videoFile, soundFile].compactMap { $0?.lastPathComponent })
        let files = (try? FileManager.default.contentsOfDirectory(
            at: folder, includingPropertiesForKeys: nil
        )) ?? []
        for file in files where !kept.contains(file.lastPathComponent) {
            try? FileManager.default.removeItem(at: file)
        }
    }

    /// The file a URL is kept in: named after the URL, so a new file at
    /// another address is downloaded again.
    func localFile(for remote: URL) -> URL {
        let name = "\(Self.fnv1a(remote.absoluteString))-\(remote.lastPathComponent)"
        return folder.appendingPathComponent(name)
    }

    /// A hash that stays the same from launch to launch (`hashValue` does
    /// not).
    static func fnv1a(_ text: String) -> String {
        var hash: UInt64 = 0xcbf29ce484222325
        for byte in text.utf8 {
            hash ^= UInt64(byte)
            hash = hash &* 0x100000001b3
        }
        return String(hash, radix: 16)
    }

    // MARK: - Network

    private static let cacheKey = "tv.backgroundVideos"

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

    private static func downloadToTemporaryFile(_ remote: URL) async throws -> URL {
        let (file, response) = try await URLSession.shared.download(from: remote)
        guard let http = response as? HTTPURLResponse,
              (200..<300).contains(http.statusCode) else {
            throw APIError.empty
        }
        return file
    }
}
