import os
import SwiftUI
import UIKit

/// Loads station and song pictures, decodes them off the main thread and
/// keeps them in memory, so a card scrolled back into view, or Now
/// Playing opened again, shows its picture on the first frame.
///
/// `AsyncImage` kept nothing between appearances and relied on `URLCache`
/// alone, and the CDN answers with `Vary: Accept`, which the default cache
/// policy never reuses: every card that came back into view downloaded and
/// decoded its picture again (about 0.5 MB per pass over the grid) and
/// faded it in over the placeholder.
@MainActor
final class ArtworkLoader {
    static let shared: ArtworkLoader = {
        let loader = ArtworkLoader(session: makeSession())
        // The decoded pictures go first when memory runs short: a picture
        // shown again comes back from the disk cache, without the network.
        NotificationCenter.default.addObserver(
            forName: UIApplication.didReceiveMemoryWarningNotification,
            object: nil,
            queue: .main
        ) { _ in
            MainActor.assumeIsolated { loader.removeAllImages() }
        }
        return loader
    }()

    /// Decoded pictures by URL, the sized one (see `ArtworkURL`). At 4K a
    /// grid picture is at most 600 px, 1.4 MB decoded (a 512 px logo, the
    /// most common, 1 MB): 64 MB keeps the visible grid and a screen or two
    /// around it, with Now Playing's larger pictures. Past that the cache
    /// lets some go, and all of them on a memory warning.
    private let images: NSCache<NSURL, UIImage> = {
        let cache = NSCache<NSURL, UIImage>()
        cache.totalCostLimit = 64 << 20
        return cache
    }()

    /// Every station's logo at the size the hero and the cards ask for it
    /// (`StationLogos`), so that any station picked shows its logo in the
    /// frame of the press. Apart from `images`, which the song pictures
    /// fill and turn over. The live catalog's 70 logos take 21.5 MB decoded
    /// at 1080p (300 px) and 57.8 MB at 4K (600 px), measured 2026-12-08:
    /// the limit leaves room for a quarter more stations.
    private let logos: NSCache<NSURL, UIImage> = {
        let cache = NSCache<NSURL, UIImage>()
        cache.totalCostLimit = 72 << 20
        return cache
    }()

    /// The URLs `preload(logos:)` was given: what loads for them is kept in
    /// `logos`.
    private var logoURLs: Set<URL> = []

    /// Stations' logos at once, in parallel: few enough to leave the
    /// network to the pictures on screen.
    private static let preloadWidth = 4

    private static let log = Logger(subsystem: "ro.radiocrestin.tv", category: "Artwork")

    /// URLs the server refused or that held no picture: not asked for again
    /// on every appearance. Network errors and server faults (5xx) are not
    /// remembered, so the next appearance tries again.
    private var refused: Set<URL> = []

    /// One download per URL, however many views ask for it meanwhile.
    private var inFlight: [URL: Task<UIImage?, Never>] = [:]

    private let session: URLSession

    init(session: URLSession) {
        self.session = session
    }

    /// The first of `urls` in memory, whatever is known of those before
    /// it: the station's logo shows while the song's picture loads (the
    /// user: "display it until the song thumbnail is loaded").
    func anyCachedImage(for urls: [URL]) -> UIImage? {
        urls.lazy.compactMap { self.memoryImage(for: $0) }.first
    }

    private func memoryImage(for url: URL) -> UIImage? {
        images.object(forKey: url as NSURL) ?? logos.object(forKey: url as NSURL)
    }

    /// The first of `urls` that loads, tried in order; nil when none does.
    func image(for urls: [URL]) async -> UIImage? {
        for url in urls {
            if let image = await image(for: url) { return image }
        }
        return nil
    }

    func image(for url: URL) async -> UIImage? {
        if let image = memoryImage(for: url) { return image }
        if refused.contains(url) { return nil }
        let task = inFlight[url] ?? startLoading(url)
        return await task.value
    }

    func removeAllImages() {
        images.removeAllObjects()
        logos.removeAllObjects()
    }

    /// Loads the stations' logos, `urls`, into memory and keeps them there,
    /// a few at a time and at the caller's priority. Those already loading
    /// or in memory are not asked for again.
    func preload(logos urls: [URL]) async {
        logoURLs.formUnion(urls)
        for url in urls {
            // Loaded before it was known as a logo: moved where it stays.
            if let image = images.object(forKey: url as NSURL) {
                logos.setObject(image, forKey: url as NSURL, cost: image.byteCount)
                images.removeObject(forKey: url as NSURL)
            }
        }
        let missing = urls.filter { memoryImage(for: $0) == nil && !refused.contains($0) }
        for start in stride(from: 0, to: missing.count, by: Self.preloadWidth) {
            guard !Task.isCancelled else { return }
            let batch = missing[start..<min(start + Self.preloadWidth, missing.count)]
            await withTaskGroup(of: Void.self) { group in
                for url in batch {
                    group.addTask { @MainActor in _ = await self.image(for: url) }
                }
            }
        }
        let kept = urls.compactMap { logos.object(forKey: $0 as NSURL) }
        let megabytes = Double(kept.reduce(0) { $0 + $1.byteCount }) / Double(1 << 20)
        Self.log.notice(
            "Station logos in memory: \(kept.count, privacy: .public) of \(urls.count, privacy: .public), \(megabytes, format: .fixed(precision: 1), privacy: .public) MB"
        )
    }

    private func startLoading(_ url: URL) -> Task<UIImage?, Never> {
        // Not tied to the view that asked: a card scrolled past still fills
        // the cache for its way back.
        let task = Task { [session] in
            let result = await ArtworkDownload.run(url, with: session)
            finish(url, with: result)
            return result.image
        }
        inFlight[url] = task
        return task
    }

    private func finish(_ url: URL, with result: ArtworkDownload.Result) {
        inFlight[url] = nil
        switch result {
        case .image(let image):
            let cache = logoURLs.contains(url) ? logos : images
            cache.setObject(image, forKey: url as NSURL, cost: image.byteCount)
        case .refused:
            refused.insert(url)
        case .failed:
            break
        }
    }

    /// A session that serves a stored answer without asking the network,
    /// from a disk cache of its own that also lasts across launches.
    ///
    /// The CDN signs every URL for one picture at one size and serves it
    /// `immutable`, so a stored answer is always the right one. The
    /// default policy went back to the network every time: the answers
    /// carry `Vary: Accept`, which `URLCache` does not match on its own.
    private static func makeSession() -> URLSession {
        let configuration = URLSessionConfiguration.default
        configuration.requestCachePolicy = .returnCacheDataElseLoad
        configuration.urlCache = URLCache(
            memoryCapacity: 4 << 20,
            diskCapacity: 64 << 20,
            directory: FileManager.default
                .urls(for: .cachesDirectory, in: .userDomainMask).first?
                .appending(path: "Artwork", directoryHint: .isDirectory)
        )
        return URLSession(configuration: configuration)
    }
}

/// Downloading and decoding one picture, always off the main thread.
private enum ArtworkDownload {
    enum Result {
        case image(UIImage)
        /// A refusal (HTTP 4xx) or bytes that are no picture.
        case refused
        /// No answer, or a server fault (5xx): worth asking again later.
        case failed

        var image: UIImage? {
            if case .image(let image) = self { return image }
            return nil
        }
    }

    /// `@concurrent` so the decoding never runs on the caller's actor (the
    /// main one), whatever the module's concurrency settings make of a
    /// plain `nonisolated async` function.
    @concurrent
    nonisolated static func run(
        _ url: URL,
        with session: URLSession
    ) async -> Result {
        guard let (data, response) = try? await session.data(from: url) else {
            return .failed
        }
        if let http = response as? HTTPURLResponse,
           !(200..<300).contains(http.statusCode) {
            forget(url, in: session)
            return http.statusCode >= 500 ? .failed : .refused
        }
        // Decoded here once, rather than lazily wherever it is first drawn.
        guard let image = UIImage(data: data)?.preparingForDisplay() else {
            forget(url, in: session)
            return .refused
        }
        return .image(image)
    }

    /// Drops a stored error answer: the cache-first policy would otherwise
    /// serve it again on every later launch.
    private nonisolated static func forget(_ url: URL, in session: URLSession) {
        session.configuration.urlCache?.removeCachedResponse(
            for: URLRequest(url: url)
        )
    }
}

private extension UIImage {
    /// Decoded size in bytes, the memory cache's cost.
    var byteCount: Int {
        guard let cgImage else { return 1 }
        return cgImage.bytesPerRow * cgImage.height
    }

    /// Tells pictures apart by object, as `===` does.
    var identity: ObjectIdentifier { ObjectIdentifier(self) }
}

/// A remote picture through `ArtworkLoader`, cropped to cover its slot.
///
/// What is in memory shows on the first frame: the first of `urls` there,
/// or else a stand-in, so the station's logo shows until the song's picture
/// has loaded, never a blank slot (the user: "display it until the song
/// thumbnail is loaded"). `urls` are tried in order and the first that
/// loads wins. When `urls` change for the same subject (a new song), the
/// picture on screen stays until the next one is ready, which then fades in
/// over it while it stays fully opaque: a crossfade of two part transparent
/// pictures let the dark backdrop through, and the artwork dimmed for a
/// moment.
///
/// Another station's picture replaces the last one's in the frame the
/// station changes, as a cut (`StationChange`): its song's picture or its
/// logo from memory, else nothing over the placeholder behind. The last
/// station's picture never stays on the new one: it stayed until the new
/// one had loaded, seconds for a song's picture on a slow network (the
/// user: "when i change the station the station thumbnail was not
/// changed"). What loads after the change replaces the logo or the
/// placeholder as a cut too (the user: "when i press the next button, i
/// want the station name to render extremly fast and also the station
/// thumbnail, very low latency"; it faded in over 0.3 s).
struct ArtworkImage: View {
    let urls: [URL]
    /// Pictures in memory that show while `urls` load: the station's logo
    /// at the size every station's is kept at (`StationLogos`).
    var standIns: [URL] = []
    /// The station the picture is of; nil for pictures of one subject.
    var station: Int? = nil
    /// How the next picture fades in: the app's content-change fade, or a
    /// slower one for the background pictures.
    var fade: Animation = ArtworkImage.contentFade

    /// The pictures on screen, the newest on top: one, or two while the
    /// newest fades in.
    @State private var layers: [UIImage]
    /// The station changed and its picture from `urls` has not loaded yet:
    /// it comes as a cut.
    @State private var stationChangeIsPending = false
    /// The station changed and none of its pictures showed yet: the first
    /// one is the start's `picture` milestone.
    @State private var awaitsStationPicture = false

    init(
        urls: [URL],
        standIns: [URL] = [],
        station: Int? = nil,
        fade: Animation = ArtworkImage.contentFade
    ) {
        self.urls = urls
        self.standIns = standIns
        self.station = station
        self.fade = fade
        // Only for a new view: one already on screen keeps its pictures
        // while the next `urls` load.
        _layers = State(
            initialValue: ArtworkLoader.shared.anyCachedImage(for: urls + standIns)
                .map { [$0] } ?? []
        )
    }

    /// The app's content-change fade.
    static let contentFade = Animation.easeInOut(duration: 0.25)

    var body: some View {
        Color.clear
            .overlay {
                ZStack {
                    ForEach(layers, id: \.identity) { image in
                        AspectFillImage(image: Image(uiImage: image))
                            .transition(.opacity)
                    }
                }
            }
            // Decorative: a title next to it names what it shows.
            .accessibilityHidden(true)
            // Before the frame is drawn: a state change here is part of
            // the same update.
            .onChange(of: station) { _, _ in stationChanged() }
            .task(id: urls) {
                let image = await ArtworkLoader.shared.image(for: urls)
                guard !Task.isCancelled else { return }
                show(image ?? ArtworkLoader.shared.anyCachedImage(for: standIns))
            }
    }

    /// The new station's picture in memory, its song's or its logo,
    /// replaces the last station's in this frame; without one, the
    /// placeholder behind shows until a picture loads.
    private func stationChanged() {
        let image = ArtworkLoader.shared.anyCachedImage(for: urls + standIns)
        withTransaction(StationChange.transaction) {
            layers = image.map { [$0] } ?? []
        }
        stationChangeIsPending = true
        awaitsStationPicture = image == nil
        if image != nil { StationStartTimeline.shared.reached(.picture) }
    }

    private func show(_ image: UIImage?) {
        let isStationsFirst = stationChangeIsPending
        stationChangeIsPending = false
        guard let image else {
            // Nothing loads for these URLs: what is behind shows again.
            isStationsFirst
                ? StationChange.cut { layers = [] }
                : withAnimation(fade) { layers = [] }
            return
        }
        guard image !== layers.last else { return }
        if awaitsStationPicture {
            awaitsStationPicture = false
            StationStartTimeline.shared.reached(.picture)
        }
        if isStationsFirst {
            StationChange.cut { layers = [image] }
            return
        }
        withAnimation(fade) {
            // A picture back before the one over it finished fading in
            // (next, then previous at once) moves to the top: twice in
            // the list, its id would name two layers.
            layers.removeAll { $0 === image }
            layers.append(image)
        } completion: {
            // The pictures under it no longer show. A first picture has
            // none, and its card is not updated again.
            if let index = layers.firstIndex(where: { $0 === image }),
               index > 0 {
                layers.removeFirst(index)
            }
        }
    }
}
