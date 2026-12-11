import Foundation

/// A listener's review of a station, as the website lists them: its stars,
/// its words (often none) and the day it was written. A like or a dislike
/// of a song is one too, about that song when the API knew its id.
struct StationReview: Identifiable, Equatable {
    let id: Int
    /// 1 to 5 (the API keeps 0 to 5).
    let stars: Int
    /// Trimmed; empty when the listener wrote nothing.
    let message: String
    let songId: Int?
    let createdAt: Date
}

extension StationReview: Decodable {
    private enum CodingKeys: String, CodingKey {
        case id, stars, message
        case songId = "song_id"
        case createdAt = "created_at"
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(Int.self, forKey: .id)
        stars = min(max(try container.decode(Int.self, forKey: .stars), 0), 5)
        message = (try container.decodeIfPresent(String.self, forKey: .message) ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        songId = try container.decodeIfPresent(Int.self, forKey: .songId)
        let created = try container.decode(String.self, forKey: .createdAt)
        guard let date = Self.date(from: created) else {
            throw DecodingError.dataCorruptedError(
                forKey: .createdAt, in: container,
                debugDescription: "Not an ISO 8601 date: \(created)"
            )
        }
        createdAt = date
    }

    /// The API's dates carry microseconds ("2026-12-11T08:48:40.849589+00:00").
    static func date(from text: String) -> Date? {
        withFraction.date(from: text) ?? withoutFraction.date(from: text)
    }

    private static let withFraction: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }()

    private static let withoutFraction = ISO8601DateFormatter()
}

/// Lists a station's reviews, newest first, as the website does:
/// `GET /reviews?station_id=<id>&timestamp=<t>`. The API lists every
/// review it keeps as verified, which a new one is from the start: only an
/// admin hides one. The timestamp, rounded to 10 s as the website sends
/// it, spares the redirect the API answers without one; the API's cache
/// keeps each such list for those 10 s.
struct StationReviewsClient {
    /// The most reviews the API lists at once.
    static let pageLimit = 500

    private let session: URLSession
    private let baseURL: String

    init(session: URLSession = .shared, baseURL: String = API.base) {
        self.session = session
        self.baseURL = baseURL
    }

    func reviews(ofStation id: Int, at now: Date = .now) async throws -> [StationReview] {
        guard let url = url(ofStation: id, at: now) else { throw APIError.invalidURL }
        let answer = try await RestClient(session: session).get(url, as: Answer.self)
        return answer.data.reviews
            .compactMap(\.review)
            .sorted { $0.createdAt > $1.createdAt }
    }

    func url(ofStation id: Int, at now: Date) -> URL? {
        URL(string: "\(baseURL)/reviews?station_id=\(id)&timestamp=\(roundedTimestamp(at: now))")
    }

    private struct Answer: Decodable {
        let data: Reviews

        struct Reviews: Decodable {
            let reviews: [Readable]
        }
    }

    /// One review the app could not read leaves the others listed.
    private struct Readable: Decodable {
        let review: StationReview?

        init(from decoder: Decoder) throws {
            review = try? StationReview(from: decoder)
        }
    }
}

/// What a review's words say: the listener's own, or a song liked or not,
/// which the apps write in English ("I like: Har - Cor", see
/// `SongRating.review(of:)`), told here in Romanian.
enum ReviewWords: Equatable {
    case none
    case text(String)
    case likedSong(String)
    case dislikedSong(String)

    init(_ message: String) {
        if let song = Self.subject(of: message, after: "I like:") {
            self = .likedSong(song)
        } else if let song = Self.subject(of: message, after: "I don't like:") {
            self = .dislikedSong(song)
        } else {
            self = message.isEmpty ? .none : .text(message)
        }
    }

    /// The line shown, or nil for a review without words.
    var line: String? {
        switch self {
        case .none: return nil
        case .text(let text): return text
        case .likedSong(let song): return "A apreciat „\(song)”"
        case .dislikedSong(let song): return "Nu i-a plăcut „\(song)”"
        }
    }

    private static func subject(of message: String, after prefix: String) -> String? {
        guard message.hasPrefix(prefix) else { return nil }
        let song = message.dropFirst(prefix.count).trimmingCharacters(in: .whitespaces)
        return song.isEmpty ? nil : song
    }
}
