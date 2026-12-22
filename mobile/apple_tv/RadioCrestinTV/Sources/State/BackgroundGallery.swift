import Foundation

/// The pictures shown full screen behind the player and in the
/// screensaver: the pictures of the season from the backend
/// (`/api/v1/background-images/?season=current`), 50 at a time, in an
/// order of this TV's own, one after the other. While it is dark outside
/// (`SolarClock`) only the night pictures show, by day only the others.
/// While the song heard has categories (moods), the pictures sharing one
/// come up more often (`weightedPick`).
///
/// Once every picture of the hour in a batch has shown, the next batch
/// takes over; it is asked for as soon as a batch arrives, and its first
/// picture loaded, so the change shows no gap. The backend walks the
/// season's whole pool before a picture comes back.
///
/// The batch on screen is kept for the next launch, so pictures show
/// before the API answers, and also without it.
@MainActor
final class BackgroundGallery: ObservableObject {
    struct Picture: Codable, Equatable {
        let id: Int
        let url: String
        let description: String
        let photographer: String
        /// "day", "night" or "any"; nil from a list saved before it.
        var timeOfDay: String?
        /// The moods it suits ("craciun", "linistit"); nil from an API or
        /// a saved list before them.
        var categories: [String]?

        enum CodingKeys: String, CodingKey {
            case id, url, description, photographer, categories
            case timeOfDay = "time_of_day"
        }

        func shows(atNight night: Bool) -> Bool {
            switch timeOfDay {
            case "night": night
            case "day": !night
            default: true
            }
        }
    }

    /// Up to 50 pictures of the season, and where the walk goes on.
    struct Batch: Decodable, Equatable {
        let images: [Picture]
        /// The batch to ask for once these have shown; 0 starts a new walk.
        let nextBatch: Int
        /// The order of the walk, sent back with its next batches.
        let seed: String?

        enum CodingKeys: String, CodingKey {
            case images, seed
            case nextBatch = "next_batch"
        }

        init(images: [Picture], nextBatch: Int, seed: String?) {
            self.images = images
            self.nextBatch = nextBatch
            self.seed = seed
        }

        /// A backend from before the batches answers with every picture
        /// and no `next_batch`: one walk, asked for again from its start.
        init(from decoder: Decoder) throws {
            let container = try decoder.container(keyedBy: CodingKeys.self)
            images = try container.decode([Picture].self, forKey: .images)
            nextBatch = try container.decodeIfPresent(Int.self, forKey: .nextBatch) ?? 0
            seed = try container.decodeIfPresent(String.self, forKey: .seed)
        }
    }

    /// Which batch to ask for: `seed` nil starts a walk in the order of
    /// the hour.
    struct BatchRequest: Equatable {
        var number = 0
        var seed: String?
    }

    /// Wide enough for a 1080p screen; a 4K picture would push the station
    /// logos out of the shared image cache (64 MB).
    static let screenPixels: CGFloat = 1920

    /// The picture on screen; nil until the list loads (the player then
    /// keeps its blurred artwork).
    @Published private(set) var current: Picture?

    /// Every picture of the batch; `pictures` holds those of the time of
    /// day, in the order they show.
    private var all: [Picture] = []
    private var pictures: [Picture] = []
    private var index = 0
    private var showsNight = false
    /// Night pictures only, whatever the sun: the night mode's hours
    /// (`NightModes.isNightTime`).
    private var forcesNight = false
    private var rotation: Task<Void, Never>?
    /// The pictures of this batch that have shown.
    private var shown: Set<Int> = []
    /// Whether a batch came from the API since launch.
    private var hasBatch = false
    /// The batch after this one, and the request it comes from.
    private var following = BatchRequest()
    private var upcoming: Batch?
    /// The picture of `upcoming` that shows first, loaded ahead.
    private var upcomingFirst: Picture?
    private var loadingUpcoming: Task<Void, Never>?
    private let defaults: UserDefaults
    private let fetch: (BatchRequest) async throws -> Batch
    private let preload: (Picture) -> Void
    private let isDark: () -> Bool
    private let songCategories: () -> Set<String>
    /// A whole number in 0..<its argument, at random.
    private let roll: (Int) -> Int

    init(
        defaults: UserDefaults = .standard,
        fetch: ((BatchRequest) async throws -> Batch)? = nil,
        preload: ((Picture) -> Void)? = nil,
        isDark: (() -> Bool)? = nil,
        songCategories: (() -> Set<String>)? = nil,
        roll: @escaping (Int) -> Int = { Int.random(in: 0..<$0) }
    ) {
        self.defaults = defaults
        self.fetch = fetch ?? Self.fetchFromAPI
        self.preload = preload ?? Self.preloadImage
        self.isDark = isDark ?? {
            SolarClock.isDark(at: Date(), in: SolarClock.place(for: .current))
        }
        self.songCategories = songCategories ?? {
            HeardSongCategories.shared.categories
        }
        self.roll = roll
        if let data = defaults.data(forKey: Self.cacheKey),
           let saved = try? JSONDecoder().decode([Picture].self, from: data) {
            adopt(saved)
        }
    }

    /// Loads the first batch of the season, once; the saved one stays
    /// when the API does not answer, and the next call tries again.
    func refresh() async {
        guard !hasBatch,
              let batch = try? await fetch(BatchRequest()),
              !batch.images.isEmpty, !hasBatch
        else { return }
        hasBatch = true
        take(batch, first: nil)
    }

    /// Moves to the next picture every `interval` seconds until stopped.
    func rotate(every interval: TimeInterval) {
        rotation?.cancel()
        rotation = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(interval))
                guard !Task.isCancelled else { return }
                self?.advance()
            }
        }
    }

    func stopRotating() {
        rotation?.cancel()
        rotation = nil
    }

    /// A picture from the whole batch, whatever the hour; another than
    /// `exclude` when there is one.
    func anyPicture(other exclude: Picture? = nil) -> Picture? {
        let others = all.filter { $0 != exclude }
        return (others.isEmpty ? all : others).randomElement()
    }

    /// The next picture; after the last, the list in a new order, or the
    /// next batch once every picture of the hour has shown. At dusk and
    /// at dawn the other time of day's pictures take over. While the song
    /// heard shares a category with some of the hour's pictures, a
    /// weighted draw picks it instead (`weightedPick`).
    func advance() {
        if showsNightNow != showsNight {
            adopt(all)
            return
        }
        guard !pictures.isEmpty else { return }
        if batchHasShown, let upcoming {
            take(upcoming, first: upcomingFirst)
            return
        }
        if batchHasShown { loadUpcoming() }
        if let picked = Self.weightedPick(
            from: pictures, songCategories: songCategories(),
            after: current, roll: roll
        ) {
            show(picked)
            return
        }
        stepOrder()
        // A draw may have shown the order's next picture already.
        if pictures[index] == current, pictures.count > 1 {
            stepOrder()
        }
        show(pictures[index])
    }

    /// Every picture of the hour in this batch has been on screen.
    private var batchHasShown: Bool {
        pictures.allSatisfy { shown.contains($0.id) }
    }

    private func show(_ picture: Picture) {
        current = picture
        shown.insert(picture.id)
    }

    private func stepOrder() {
        index += 1
        if index >= pictures.count {
            pictures = Self.reshuffled(pictures, after: current)
            index = 0
        }
    }

    /// Shows `batch` from now on (from `first` when it has a picture of
    /// the hour), keeps it for the next launch and asks for the next.
    private func take(_ batch: Batch, first: Picture?) {
        following = BatchRequest(
            number: batch.nextBatch,
            seed: batch.nextBatch == 0 ? nil : batch.seed
        )
        upcoming = nil
        upcomingFirst = nil
        loadingUpcoming?.cancel()
        loadingUpcoming = nil
        shown = []
        if let data = try? JSONEncoder().encode(batch.images) {
            defaults.set(data, forKey: Self.cacheKey)
        }
        adopt(batch.images, first: first)
        loadUpcoming()
    }

    /// Asks for the batch after this one, unless it is here or on its way;
    /// its first picture of the hour starts loading at once.
    private func loadUpcoming() {
        guard hasBatch, upcoming == nil, loadingUpcoming == nil else { return }
        let request = following
        loadingUpcoming = Task { [weak self] in
            let batch = try? await self?.fetch(request)
            guard let self, !Task.isCancelled else { return }
            loadingUpcoming = nil
            guard let batch, !batch.images.isEmpty else { return }
            upcoming = batch
            let night = showsNightNow
            upcomingFirst = batch.images.shuffled().first {
                $0.shows(atNight: night)
            } ?? batch.images.first
            if let upcomingFirst { preload(upcomingFirst) }
        }
    }

    private func adopt(_ list: [Picture], first: Picture? = nil) {
        all = list
        showsNight = showsNightNow
        let ofTheHour = list.filter { $0.shows(atNight: showsNight) }
        // A list without a picture for the hour shows what it has, and
        // not the picture on screen first.
        var order = Self.reshuffled(
            ofTheHour.isEmpty ? list : ofTheHour, after: current
        )
        if let first, first != current, let at = order.firstIndex(of: first) {
            order.swapAt(0, at)
        }
        pictures = order
        index = 0
        current = pictures.first
        if let current { shown.insert(current.id) }
    }

    /// Night pictures only while `on`; the change shows at once.
    func forceNight(_ on: Bool) {
        guard on != forcesNight else { return }
        forcesNight = on
        if !all.isEmpty { adopt(all) }
    }

    private var showsNightNow: Bool { forcesNight || isDark() }

    /// How much a category shared with the song heard adds to a picture's
    /// weight of 1: one shared makes it 5 times as likely as a picture
    /// sharing none, which still keeps its chance.
    static let weightPerSharedCategory = 4

    static func weight(
        of picture: Picture,
        songCategories: Set<String>
    ) -> Int {
        let shared = songCategories.intersection(picture.categories ?? [])
        return 1 + weightPerSharedCategory * shared.count
    }

    /// The next picture for a song of `songCategories`: any of `pictures`
    /// but `shown`, in proportion to its `weight`. Nil when the song has no
    /// categories or no picture shares one: the shuffled order goes on.
    ///
    /// - Parameter roll: a whole number in 0..<its argument, at random.
    static func weightedPick(
        from pictures: [Picture],
        songCategories: Set<String>,
        after shown: Picture?,
        roll: (Int) -> Int
    ) -> Picture? {
        guard !songCategories.isEmpty else { return nil }
        let others = pictures.filter { $0 != shown }
        let candidates = others.isEmpty ? pictures : others
        let weights = candidates.map {
            weight(of: $0, songCategories: songCategories)
        }
        guard weights.contains(where: { $0 > 1 }) else { return nil }
        var remaining = roll(weights.reduce(0, +))
        for (picture, weight) in zip(candidates, weights) {
            if remaining < weight { return picture }
            remaining -= weight
        }
        return candidates.last
    }

    /// A new order whose first picture is not the one on screen.
    static func reshuffled(
        _ pictures: [Picture],
        after shown: Picture?
    ) -> [Picture] {
        var order = pictures.shuffled()
        if order.count > 1, order.first == shown {
            order.swapAt(0, 1)
        }
        return order
    }

    /// The picture's URL at `pixels` wide: images.unsplash.com and our CDN
    /// resize on request; other hosts serve their file as it is.
    static func url(of picture: Picture, pixels: CGFloat) -> URL? {
        guard var components = URLComponents(string: picture.url) else {
            return nil
        }
        switch components.host {
        case "images.unsplash.com":
            components.queryItems = [
                URLQueryItem(name: "w", value: "\(Int(pixels))"),
                URLQueryItem(name: "q", value: "75"),
                URLQueryItem(name: "fm", value: "jpg"),
                URLQueryItem(name: "fit", value: "crop"),
            ]
        case "cdn.radiocrestin.ro":
            // The API's address already picks the format and quality
            // (`f`, `q`): only the width is the app's.
            let width = Int(min(pixels, cdnWidestPixels))
            components.queryItems = setting(width: width, in: components.queryItems)
        default:
            break
        }
        return components.url
    }

    /// The widest picture the CDN makes.
    private static let cdnWidestPixels: CGFloat = 3840

    /// `items` with their `w` set to `width`, in its place, or first.
    private static func setting(width: Int, in items: [URLQueryItem]?) -> [URLQueryItem] {
        let item = URLQueryItem(name: "w", value: "\(width)")
        let items = items ?? []
        guard items.contains(where: { $0.name == "w" }) else { return [item] + items }
        return items.map { $0.name == "w" ? item : $0 }
    }

    /// The address of a batch. A new walk carries the hour, which every
    /// cache keeps the answer for: a stale copy lives no longer.
    static func address(of request: BatchRequest, at date: Date = Date()) -> URL? {
        var components = URLComponents(string: "\(API.base)/background-images/")
        var query = [
            URLQueryItem(name: "season", value: "current"),
            URLQueryItem(name: "batch", value: "\(request.number)"),
        ]
        if let seed = request.seed {
            query.append(URLQueryItem(name: "seed", value: seed))
        } else {
            let hour = roundedTimestamp(at: date, step: 3_600)
            query.append(URLQueryItem(name: "timestamp", value: "\(hour)"))
        }
        components?.queryItems = query
        return components?.url
    }

    private static let cacheKey = "tv.backgroundPictures"

    private static func fetchFromAPI(_ request: BatchRequest) async throws -> Batch {
        guard let url = address(of: request) else { throw APIError.invalidURL }
        return try await RestClient().get(url, as: Batch.self)
    }

    /// Loads the picture into the shared image cache, at the size the
    /// screen shows it, before it is on screen.
    private static func preloadImage(_ picture: Picture) {
        guard let url = url(of: picture, pixels: screenPixels) else { return }
        Task { _ = await ArtworkLoader.shared.image(for: url) }
    }
}
