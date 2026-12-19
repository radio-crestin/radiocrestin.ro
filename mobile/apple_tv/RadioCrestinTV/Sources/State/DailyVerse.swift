import Foundation

/// The verse of the day, from the backend (`/api/v1/daily-verse/`): the
/// same verse for everyone on a day in Romania.
struct DailyVerse: Codable, Equatable {
    let reference: String
    let text: String
    let translation: String
    /// A picture chosen for the verse, if any.
    let imageURL: String?
    /// The day it is the verse of, "YYYY-MM-DD".
    let date: String

    enum CodingKeys: String, CodingKey {
        case reference, text, translation, date
        case imageURL = "image_url"
    }
}

/// Keeps the verse of the day: saved with the moment it stops being the
/// day's (the next midnight in Romania, as the backend says), shown at
/// once from the saved copy on launch, and fetched again at that moment.
@MainActor
final class DailyVerseStore: ObservableObject {
    @Published private(set) var verse: DailyVerse?

    private struct Saved: Codable {
        let verse: DailyVerse
        let validUntil: Date
    }

    private var validUntil: Date?
    private var renewal: Task<Void, Never>?
    private let defaults: UserDefaults
    private let fetch: (Date) async throws -> (DailyVerse?, Date)

    private static let savedKey = "tv.dailyVerse"
    /// The next try after a failed fetch.
    private static let retryAfter: Duration = .seconds(15 * 60)

    init(
        defaults: UserDefaults = .standard,
        fetch: @escaping (Date) async throws -> (DailyVerse?, Date) = DailyVerseStore.fetchFromAPI
    ) {
        self.defaults = defaults
        self.fetch = fetch
        if let data = defaults.data(forKey: Self.savedKey),
           let saved = try? JSONDecoder().decode(Saved.self, from: data),
           saved.validUntil > Date() {
            verse = saved.verse
            validUntil = saved.validUntil
        }
    }

    /// Fetches the verse unless the saved one is still the day's, then
    /// keeps it current: once the day changes, the next one is fetched.
    func keepCurrent() {
        renewal?.cancel()
        renewal = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                if let validUntil = self.validUntil, validUntil > Date() {
                    try? await Task.sleep(for: .seconds(validUntil.timeIntervalSinceNow + 5))
                    continue
                }
                if await !self.refresh() {
                    try? await Task.sleep(for: Self.retryAfter)
                }
            }
        }
    }

    func stop() {
        renewal?.cancel()
        renewal = nil
    }

    /// True when the backend answered.
    @discardableResult
    func refresh() async -> Bool {
        guard let (fresh, until) = try? await fetch(Date()) else { return false }
        verse = fresh
        validUntil = until
        if let fresh, let data = try? JSONEncoder().encode(Saved(verse: fresh, validUntil: until)) {
            defaults.set(data, forKey: Self.savedKey)
        } else {
            defaults.removeObject(forKey: Self.savedKey)
        }
        return true
    }

    // MARK: - API

    private struct Envelope: Decodable {
        let verse: DailyVerse?
        let validUntil: String

        enum CodingKeys: String, CodingKey {
            case verse
            case validUntil = "valid_until"
        }
    }

    /// The day in Romania goes in the address, so a cached copy of the
    /// day before is never the one asked for.
    nonisolated static func fetchFromAPI(at now: Date) async throws -> (DailyVerse?, Date) {
        let day = Int(romanianDayStart(of: now).timeIntervalSince1970)
        guard let url = URL(string: "\(API.base)/daily-verse/?timestamp=\(day)") else {
            throw APIError.invalidURL
        }
        let envelope = try await RestClient().get(url, as: Envelope.self)
        let until = ISO8601DateFormatter().date(from: envelope.validUntil)
            ?? romanianDayStart(of: now).addingTimeInterval(86_400)
        return (envelope.verse, until)
    }

    nonisolated static func romanianDayStart(of date: Date) -> Date {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Bucharest") ?? .current
        return calendar.startOfDay(for: date)
    }
}
