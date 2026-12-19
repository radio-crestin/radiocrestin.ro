import Foundation

/// Large media files (the fireplace's video and sound) downloaded once into
/// the caches folder and played from there, never from the network.
///
/// Each copy is kept under its address and its version (the server's ETag,
/// else its size): a copy is checked against the server once a day with a
/// conditional request, which costs nothing while the file is unchanged
/// (304) and brings the new version when it changed. Without the network
/// the copy kept goes on playing. The copies survive launches; tvOS may
/// empty the caches folder when it lacks room, and the next look downloads
/// them again.
@MainActor
final class MediaFileCache {
    /// A copy on this Apple TV.
    struct Entry: Codable, Equatable {
        let url: String
        /// Its file in the folder; a new version gets a new name, so a
        /// player holding the old one is never fed the new bytes midway.
        let name: String
        let etag: String?
        let length: Int64?
        var checkedAt: Date
    }

    /// What the server answered.
    enum Fetched: Sendable, Equatable {
        /// 304: the copy kept is the current one.
        case notModified
        /// A downloaded file (moved into the cache by the caller).
        case file(URL, etag: String?, length: Int64?)
    }

    /// Downloads `remote`, conditionally when an ETag is known, reporting
    /// its progress (0…1) as it goes.
    typealias Fetch = @Sendable (
        _ remote: URL,
        _ etag: String?,
        _ progress: @escaping @Sendable (Double) -> Void
    ) async throws -> Fetched

    let folder: URL
    private let defaults: UserDefaults
    private let key: String
    private let fetch: Fetch
    private let checkEvery: TimeInterval
    private let now: () -> Date
    private var entries: [String: Entry]

    init(
        folder: URL,
        defaults: UserDefaults = .standard,
        key: String,
        fetch: @escaping Fetch = MediaDownloader.fetch,
        checkEvery: TimeInterval = 24 * 3600,
        now: @escaping () -> Date = Date.init
    ) {
        self.folder = folder
        self.defaults = defaults
        self.key = key
        self.fetch = fetch
        self.checkEvery = checkEvery
        self.now = now
        let saved = defaults.data(forKey: key)
            .flatMap { try? JSONDecoder().decode([Entry].self, from: $0) } ?? []
        entries = Dictionary(saved.map { ($0.url, $0) }, uniquingKeysWith: { _, last in last })
    }

    /// The copy kept for `remote`, if its file is still here.
    func cachedFile(for remote: URL) -> URL? {
        guard let entry = entries[remote.absoluteString] else { return nil }
        let file = folder.appendingPathComponent(entry.name)
        return FileManager.default.fileExists(atPath: file.path) ? file : nil
    }

    /// The file for `remote`: the copy kept (checked once a day), else a
    /// download. Throws only when no copy is here and the download failed.
    func file(
        for remote: URL,
        progress: @escaping @Sendable (Double) -> Void = { _ in }
    ) async throws -> URL {
        guard let kept = cachedFile(for: remote),
              let entry = entries[remote.absoluteString] else {
            return try await download(remote, etag: nil, progress: progress)
        }
        guard now().timeIntervalSince(entry.checkedAt) >= checkEvery else { return kept }
        do {
            switch try await fetch(remote, entry.etag, { _ in }) {
            case .notModified:
                entries[remote.absoluteString]?.checkedAt = now()
                save()
                return kept
            case let .file(file, etag, length):
                return try store(file, for: remote, etag: etag, length: length)
            }
        } catch {
            // Offline, or the server failing: the copy kept plays on.
            return kept
        }
    }

    /// Removes every copy but those of `remotes`, and anything else in the
    /// folder (an older version, a download cut short).
    func keepOnly(_ remotes: [URL]) {
        let urls = Set(remotes.map(\.absoluteString))
        entries = entries.filter { urls.contains($0.key) }
        save()
        let kept = Set(entries.values.map(\.name))
        let files = (try? FileManager.default.contentsOfDirectory(
            at: folder, includingPropertiesForKeys: nil
        )) ?? []
        for file in files where !kept.contains(file.lastPathComponent) {
            try? FileManager.default.removeItem(at: file)
        }
    }

    // MARK: - Storing

    private func download(
        _ remote: URL,
        etag: String?,
        progress: @escaping @Sendable (Double) -> Void
    ) async throws -> URL {
        switch try await fetch(remote, etag, progress) {
        case .notModified:
            // Never asked conditionally without a copy; a broken server.
            throw URLError(.badServerResponse)
        case let .file(file, etag, length):
            return try store(file, for: remote, etag: etag, length: length)
        }
    }

    private func store(_ downloaded: URL, for remote: URL, etag: String?, length: Int64?) throws -> URL {
        let name = Self.name(for: remote, etag: etag, length: length)
        let target = folder.appendingPathComponent(name)
        let manager = FileManager.default
        try manager.createDirectory(at: folder, withIntermediateDirectories: true)
        try? manager.removeItem(at: target)
        try manager.moveItem(at: downloaded, to: target)
        if let old = entries[remote.absoluteString], old.name != name {
            try? manager.removeItem(at: folder.appendingPathComponent(old.name))
        }
        entries[remote.absoluteString] = Entry(
            url: remote.absoluteString, name: name, etag: etag, length: length, checkedAt: now()
        )
        save()
        return target
    }

    private func save() {
        let list = entries.values.sorted { $0.url < $1.url }
        if let data = try? JSONEncoder().encode(list) {
            defaults.set(data, forKey: key)
        }
    }

    /// "<address hash>-<version hash>-hearth.mp4".
    static func name(for remote: URL, etag: String?, length: Int64?) -> String {
        let version = etag ?? length.map(String.init) ?? ""
        return "\(fnv1a(remote.absoluteString))-\(fnv1a(version))-\(remote.lastPathComponent)"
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
}

/// Downloads a file with URLSession's download task, which writes to disk
/// as it goes and reports its progress.
final class MediaDownloader: NSObject, URLSessionDownloadDelegate, @unchecked Sendable {
    private let progress: @Sendable (Double) -> Void
    private var continuation: CheckedContinuation<MediaFileCache.Fetched, Error>?
    private var result: Result<MediaFileCache.Fetched, Error>?
    private let lock = NSLock()

    private init(progress: @escaping @Sendable (Double) -> Void) {
        self.progress = progress
    }

    /// `MediaFileCache.Fetch`: a 304 for an unchanged file, else the file
    /// downloaded to a temporary place.
    static let fetch: MediaFileCache.Fetch = { remote, etag, progress in
        var request = URLRequest(url: remote, timeoutInterval: 60)
        if let etag { request.setValue(etag, forHTTPHeaderField: "If-None-Match") }
        let configuration = URLSessionConfiguration.ephemeral
        // The file is the cache; URLCache would keep a second copy.
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        let downloader = MediaDownloader(progress: progress)
        let session = URLSession(configuration: configuration, delegate: downloader, delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                downloader.start(session.downloadTask(with: request), continuation: continuation)
            }
        } onCancel: {
            session.invalidateAndCancel()
        }
    }

    private func start(
        _ task: URLSessionDownloadTask,
        continuation: CheckedContinuation<MediaFileCache.Fetched, Error>
    ) {
        lock.withLock { self.continuation = continuation }
        task.resume()
    }

    func urlSession(
        _ session: URLSession, downloadTask: URLSessionDownloadTask,
        didWriteData bytesWritten: Int64, totalBytesWritten: Int64,
        totalBytesExpectedToWrite: Int64
    ) {
        guard totalBytesExpectedToWrite > 0 else { return }
        progress(min(1, Double(totalBytesWritten) / Double(totalBytesExpectedToWrite)))
    }

    func urlSession(
        _ session: URLSession, downloadTask: URLSessionDownloadTask,
        didFinishDownloadingTo location: URL
    ) {
        // The file at `location` is gone once this returns: moved now.
        let outcome: Result<MediaFileCache.Fetched, Error>
        let http = downloadTask.response as? HTTPURLResponse
        switch http?.statusCode {
        case 304:
            outcome = .success(.notModified)
        case let status? where (200..<300).contains(status):
            let kept = FileManager.default.temporaryDirectory
                .appendingPathComponent(UUID().uuidString)
            do {
                try FileManager.default.moveItem(at: location, to: kept)
                let length = Int64(http?.value(forHTTPHeaderField: "Content-Length") ?? "")
                    ?? downloadTask.countOfBytesReceived
                outcome = .success(.file(kept, etag: http?.value(forHTTPHeaderField: "ETag"), length: length))
            } catch {
                outcome = .failure(error)
            }
        default:
            outcome = .failure(URLError(.badServerResponse))
        }
        lock.withLock { result = outcome }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        let continuation = lock.withLock {
            defer { self.continuation = nil }
            return self.continuation
        }
        let outcome = lock.withLock { result }
        if let error {
            continuation?.resume(throwing: error)
        } else {
            continuation?.resume(with: outcome ?? .failure(URLError(.badServerResponse)))
        }
    }
}
