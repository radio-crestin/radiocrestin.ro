import Foundation

/// The pictures shown full screen behind the player and in the
/// screensaver: the backend's list (`/api/v1/background-images/`), in an
/// order of this TV's own, one after the other. While it is dark outside
/// (`SolarClock`) only the night pictures show, by day only the others.
///
/// The list is kept for the next launch, so the pictures show before the
/// API answers, and also without it.
@MainActor
final class BackgroundGallery: ObservableObject {
    struct Picture: Codable, Equatable {
        let id: Int
        let url: String
        let description: String
        let photographer: String
        /// "day", "night" or "any"; nil from a list saved before it.
        var timeOfDay: String?

        enum CodingKeys: String, CodingKey {
            case id, url, description, photographer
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

    /// The picture on screen; nil until the list loads (the player then
    /// keeps its blurred artwork).
    @Published private(set) var current: Picture?

    /// Every picture of the list; `pictures` holds those of the time of
    /// day, in the order they show.
    private var all: [Picture] = []
    private var pictures: [Picture] = []
    private var index = 0
    private var showsNight = false
    /// Night pictures only, whatever the sun: the night mode's hours
    /// (`NightModes.isNightTime`).
    private var forcesNight = false
    private var rotation: Task<Void, Never>?
    private let defaults: UserDefaults
    private let fetch: () async throws -> [Picture]
    private let isDark: () -> Bool

    init(
        defaults: UserDefaults = .standard,
        fetch: (() async throws -> [Picture])? = nil,
        isDark: (() -> Bool)? = nil
    ) {
        self.defaults = defaults
        self.fetch = fetch ?? Self.fetchFromAPI
        self.isDark = isDark ?? {
            SolarClock.isDark(at: Date(), in: SolarClock.place(for: .current))
        }
        if let data = defaults.data(forKey: Self.cacheKey),
           let saved = try? JSONDecoder().decode([Picture].self, from: data) {
            adopt(saved)
        }
    }

    /// Loads the list, keeping the saved one when the API does not answer.
    func refresh() async {
        guard let fresh = try? await fetch(), !fresh.isEmpty else { return }
        if let data = try? JSONEncoder().encode(fresh) {
            defaults.set(data, forKey: Self.cacheKey)
        }
        guard fresh != all else { return }
        adopt(fresh)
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

    /// A picture from the whole list, whatever the hour; another than
    /// `exclude` when there is one.
    func anyPicture(other exclude: Picture? = nil) -> Picture? {
        let others = all.filter { $0 != exclude }
        return (others.isEmpty ? all : others).randomElement()
    }

    /// The next picture; after the last, the list in a new order. At dusk
    /// and at dawn the other time of day's pictures take over.
    func advance() {
        if showsNightNow != showsNight {
            adopt(all)
            return
        }
        guard !pictures.isEmpty else { return }
        index += 1
        if index >= pictures.count {
            pictures = Self.reshuffled(pictures, after: current)
            index = 0
        }
        current = pictures[index]
    }

    private func adopt(_ list: [Picture]) {
        all = list
        showsNight = showsNightNow
        let ofTheHour = list.filter { $0.shows(atNight: showsNight) }
        // A list without a picture for the hour shows what it has.
        pictures = (ofTheHour.isEmpty ? list : ofTheHour).shuffled()
        index = 0
        current = pictures.first
    }

    /// Night pictures only while `on`; the change shows at once.
    func forceNight(_ on: Bool) {
        guard on != forcesNight else { return }
        forcesNight = on
        if !all.isEmpty { adopt(all) }
    }

    private var showsNightNow: Bool { forcesNight || isDark() }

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

    /// The picture's URL at `pixels` wide: images.unsplash.com resizes on
    /// request; other hosts serve their file as it is.
    static func url(of picture: Picture, pixels: CGFloat) -> URL? {
        guard var components = URLComponents(string: picture.url) else {
            return nil
        }
        guard components.host == "images.unsplash.com" else {
            return components.url
        }
        components.queryItems = [
            URLQueryItem(name: "w", value: "\(Int(pixels))"),
            URLQueryItem(name: "q", value: "75"),
            URLQueryItem(name: "fm", value: "jpg"),
            URLQueryItem(name: "fit", value: "crop"),
        ]
        return components.url
    }

    private static let cacheKey = "tv.backgroundPictures"

    private struct Envelope: Decodable {
        let images: [Picture]
    }

    /// The list changes rarely and every cache keeps it a day. The day
    /// in the address starts a new copy each day, so a stale one (the
    /// empty list cached before the pictures were added) lives no longer.
    private static func fetchFromAPI() async throws -> [Picture] {
        let day = roundedTimestamp(step: 86_400)
        guard let url = URL(
            string: "\(API.base)/background-images/?timestamp=\(day)"
        ) else {
            throw APIError.invalidURL
        }
        return try await RestClient().get(url, as: Envelope.self).images
    }
}
