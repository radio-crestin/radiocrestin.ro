import Foundation

/// What a station's reviews sheet shows and sends (`StationReviewsSheet`):
/// the station's reviews as the API lists them, and the listener's own
/// review of it, which the API keeps one of per listener (by address): a
/// new one replaces the one before.
@MainActor
final class StationReviewsModel: ObservableObject {
    enum Listing: Equatable {
        case loading
        case loaded([StationReview])
        case failed
    }

    enum Sending: Equatable {
        case idle
        case sending
        case sent
        /// What to tell the listener.
        case failed(String)
    }

    let stationId: Int
    let stationSlug: String
    let stationTitle: String

    @Published private(set) var listing: Listing = .loading
    @Published private(set) var sending: Sending = .idle
    /// The review the listener sent from here: first in the list, marked
    /// as theirs, also before the API's cache lists it.
    @Published private(set) var ownReview: StationReview?

    /// The station's figures from the catalog, until the list comes.
    private let catalogRating: Rating
    private let client: StationReviewsClient
    private let service: ReviewService
    private let onSent: (StationReview) -> Void

    struct Rating: Equatable {
        let average: Double
        let count: Int
    }

    /// As on the phone and the website.
    static let messageLimit = 500

    init(
        station: Station,
        client: StationReviewsClient = StationReviewsClient(),
        service: ReviewService = ReviewService(),
        onSent: ((StationReview) -> Void)? = nil
    ) {
        stationId = station.id
        stationSlug = station.slug
        stationTitle = station.title
        catalogRating = Rating(average: station.averageRating, count: station.reviewCount)
        self.client = client
        self.service = service
        self.onSent = onSent ?? { [id = station.id, title = station.title] review in
            Analytics.reviewSubmitted(
                stationId: id, stationName: title, stars: review.stars,
                hasMessage: !review.message.isEmpty
            )
        }
    }

    /// The reviews shown, newest first, the listener's own on top; nil
    /// until the list came.
    var reviews: [StationReview]? {
        guard case .loaded(let fetched) = listing else { return nil }
        guard let ownReview else { return fetched }
        return [ownReview] + fetched.filter { $0.id != ownReview.id }
    }

    /// The list's average and count once it came whole (the one just sent
    /// counted), else the catalog's.
    var rating: Rating {
        guard let reviews, reviews.count < StationReviewsClient.pageLimit else {
            return catalogRating
        }
        guard !reviews.isEmpty else { return Rating(average: 0, count: 0) }
        let total = reviews.reduce(0) { $0 + $1.stars }
        return Rating(average: Double(total) / Double(reviews.count), count: reviews.count)
    }

    func load() async {
        listing = .loading
        do {
            listing = .loaded(try await client.reviews(ofStation: stationId))
        } catch {
            listing = .failed
        }
    }

    /// Sends the listener's review: `stars` from 1 to 5, the message
    /// optional (trimmed, at most `messageLimit` characters).
    func send(stars: Int, message: String) async {
        guard (1...5).contains(stars), sending != .sending else { return }
        sending = .sending
        let request = ReviewRequest.station(
            id: stationId, slug: stationSlug,
            stars: stars, message: Self.trimmed(message)
        )
        do {
            let review = try await service.submit(request)
            ownReview = review
            sending = .sent
            onSent(review)
        } catch {
            sending = .failed(Self.failureMessage(for: error))
        }
    }

    /// The form opens again: what the last send said goes.
    func startWriting() {
        if sending != .sending { sending = .idle }
    }

    static func trimmed(_ message: String) -> String {
        String(message.trimmingCharacters(in: .whitespacesAndNewlines).prefix(messageLimit))
    }

    /// The phone's words (`review_modal.dart`).
    static func failureMessage(for error: Error) -> String {
        error is URLError
            ? "Eroare de conexiune. Verifică internetul și încearcă din nou."
            : "A apărut o eroare la trimiterea recenziei. Încearcă din nou mai târziu."
    }
}
