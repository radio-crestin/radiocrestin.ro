import XCTest
@testable import RadioCrestinTV

/// A station's reviews sheet: the list as the API sends it, the listener's
/// own review of the station (`ReviewRequest.station`), what the sheet
/// says of them, and the "Recenzii" row of the menu under Settings. Every
/// request goes to `ReviewStubProtocol`: no review reaches the real API.
@MainActor
final class StationReviewsTests: XCTestCase {

    private let failures = ReportedFailures()

    override func tearDown() async throws {
        ReviewStubProtocol.reset()
    }

    // MARK: - The list

    /// As the API answers `GET /reviews?station_id=1` (prod, 2026-12-11).
    private let apiReviews: [[String: Any]] = [
        [
            "__typename": "ReviewType", "id": 2856, "station_id": 1,
            "song_id": 248369, "stars": 5, "message": "",
            "created_at": "2026-12-11T08:48:40.849589+00:00",
            "updated_at": "2026-12-11T08:48:45.367442+00:00",
        ],
        [
            "__typename": "ReviewType", "id": 2568, "station_id": 1,
            "song_id": 246055, "stars": 1,
            "message": "I don't like: Gradinile Bibliei - Luigi Mitoi",
            "created_at": "2026-12-03T08:35:10.527628+00:00",
            "updated_at": "2026-12-03T08:35:10.537075+00:00",
        ],
        [
            "__typename": "ReviewType", "id": 2657, "station_id": 1,
            "song_id": NSNull(), "stars": 5, "message": "  Amin!! \n",
            "created_at": "2026-12-05T09:16:30.070851+00:00",
            "updated_at": "2026-12-05T09:16:30.092792+00:00",
        ],
    ]

    func test_the_list_asks_for_the_station_at_a_ten_second_timestamp() {
        let moment = Date(timeIntervalSince1970: 1_796_996_777)
        let url = StationReviewsClient(baseURL: "https://api.test/api/v1")
            .url(ofStation: 0, at: moment)
        // Station 0 (Aripi spre Cer) is a station like any other here.
        XCTAssertEqual(
            url?.absoluteString,
            "https://api.test/api/v1/reviews?station_id=0&timestamp=1796996770"
        )
    }

    func test_the_list_reads_the_apis_reviews_newest_first() async throws {
        try ReviewStubProtocol.serveList(apiReviews)

        let reviews = try await ReviewStubProtocol.listClient().reviews(ofStation: 1)

        XCTAssertEqual(reviews.map(\.id), [2856, 2657, 2568])
        XCTAssertEqual(reviews[1].message, "Amin!!")
        XCTAssertNil(reviews[1].songId)
        XCTAssertEqual(reviews[0].songId, 248369)
        XCTAssertEqual(reviews[2].stars, 1)
        // Microseconds and all.
        XCTAssertEqual(
            reviews[0].createdAt.timeIntervalSince1970, 1_796_978_920.849, accuracy: 0.01
        )
        let request = try XCTUnwrap(ReviewStubProtocol.received.first)
        XCTAssertEqual(request.method, "GET")
        XCTAssertTrue(request.url.absoluteString.hasPrefix(
            "\(ReviewStubProtocol.baseURL)/reviews?station_id=1&timestamp="
        ))
    }

    func test_a_review_the_app_cannot_read_leaves_the_others() async throws {
        try ReviewStubProtocol.serveList([
            apiReviews[0],
            ["id": 7, "stars": 4, "created_at": "yesterday"],
            ["id": 8, "stars": 9, "message": NSNull(),
             "created_at": "2026-12-01T10:00:00+00:00"],
        ])

        let reviews = try await ReviewStubProtocol.listClient().reviews(ofStation: 1)

        XCTAssertEqual(reviews.map(\.id), [2856, 8])
        XCTAssertEqual(reviews[1].stars, 5)
        XCTAssertEqual(reviews[1].message, "")
    }

    func test_a_list_the_api_does_not_give_throws() async {
        ReviewStubProtocol.serve(status: 502, body: "Bad gateway")
        do {
            _ = try await ReviewStubProtocol.listClient().reviews(ofStation: 1)
            XCTFail("A 502 should throw")
        } catch {}
    }

    // MARK: - What a review says

    func test_a_like_or_a_dislike_reads_in_romanian() {
        XCTAssertEqual(ReviewWords("I like: Har - Cor"), .likedSong("Har - Cor"))
        XCTAssertEqual(ReviewWords("I don't like: Har - Cor"), .dislikedSong("Har - Cor"))
        XCTAssertEqual(ReviewWords("I like: Har - Cor").line, "A apreciat „Har - Cor”")
        XCTAssertEqual(ReviewWords("I don't like: Har").line, "Nu i-a plăcut „Har”")
        XCTAssertEqual(ReviewWords("Amin!!"), .text("Amin!!"))
        XCTAssertEqual(ReviewWords("I love this radio"), .text("I love this radio"))
        XCTAssertEqual(ReviewWords(""), .none)
        XCTAssertNil(ReviewWords("").line)
    }

    func test_a_reviews_date_is_the_day_in_romania() throws {
        // 00:30 on the 11th in Bucharest, still the 10th in UTC.
        let date = try XCTUnwrap(StationReview.date(from: "2026-12-10T22:30:00+00:00"))
        XCTAssertEqual(ReviewFormat.date(date), "11 decembrie 2026")
    }

    func test_the_figures_read_as_romanian_says_them() {
        XCTAssertEqual(ReviewFormat.average(4.11), "4,1")
        XCTAssertEqual(ReviewFormat.average(5), "5,0")
        XCTAssertEqual(ReviewFormat.count(0), "Nicio recenzie încă")
        XCTAssertEqual(ReviewFormat.count(1), "o recenzie")
        XCTAssertEqual(ReviewFormat.count(12), "12 recenzii")
        XCTAssertEqual(ReviewFormat.count(47), "47 de recenzii")
    }

    func test_voiceover_reads_a_review_whole() throws {
        let review = StationReview(
            id: 1, stars: 1, message: "", songId: nil,
            createdAt: try XCTUnwrap(StationReview.date(from: "2026-12-11T10:00:00+00:00"))
        )
        XCTAssertEqual(
            ReviewFormat.spoken(review, words: .likedSong("Har"), isOwn: true),
            "Recenzia ta, 1 stea, 11 decembrie 2026, A apreciat „Har”"
        )
        XCTAssertEqual(
            ReviewFormat.spoken(review, words: .none, isOwn: false),
            "1 stea, 11 decembrie 2026"
        )
    }

    // MARK: - The listener's review

    func test_a_station_review_posts_the_station_its_slug_stars_and_words() async throws {
        let review = try await ReviewStubProtocol.service(reportFailure: failures.record)
            .submit(.station(id: 0, slug: "aripi-spre-cer", stars: 4, message: "Frumos"))

        let request = try XCTUnwrap(ReviewStubProtocol.received.first)
        XCTAssertEqual(ReviewStubProtocol.received.count, 1)
        XCTAssertEqual(request.url.absoluteString, "\(ReviewStubProtocol.baseURL)/reviews/")
        XCTAssertEqual(request.method, "POST")
        XCTAssertEqual(request.body.count, 5)
        XCTAssertEqual(request.body["station_id"] as? Int, 0)
        // The API reads station_id 0 as none: the slug finds the station.
        XCTAssertEqual(request.body["station_slug"] as? String, "aripi-spre-cer")
        XCTAssertEqual(request.body["stars"] as? Int, 4)
        XCTAssertEqual(request.body["message"] as? String, "Frumos")
        XCTAssertEqual(request.body["user_identifier"] as? String, "test-device")
        XCTAssertNil(request.body["song_id"])
        XCTAssertEqual(review.id, 4242)
        XCTAssertEqual(review.stars, 4)
        XCTAssertEqual(review.message, "Frumos")
        XCTAssertTrue(failures.all.isEmpty)
    }

    func test_a_refused_station_review_throws_and_is_reported() async throws {
        ReviewStubProtocol.serve(status: 200, body: """
        {"data":{"submit_review":{"__typename":"SubmitReviewResponse",\
        "success":false,"message":"Too many requests"}}}
        """)

        do {
            _ = try await ReviewStubProtocol.service(reportFailure: failures.record)
                .submit(.station(id: 12, slug: "s12", stars: 5, message: ""))
            XCTFail("A refusal should throw")
        } catch ReviewError.rejected(let message) {
            XCTAssertEqual(message, "Too many requests")
        }
        let failure = try XCTUnwrap(failures.all.first)
        XCTAssertEqual(failure.context, "station_review_submit")
        XCTAssertEqual(failure.extra["station_id"] as? Int, 12)
        XCTAssertEqual(failure.extra["has_message"] as? Bool, false)
    }

    func test_an_answer_without_the_review_throws() async {
        ReviewStubProtocol.serve(status: 200, body: """
        {"data":{"submit_review":{"__typename":"SubmitReviewResponse","success":true}}}
        """)
        do {
            _ = try await ReviewStubProtocol.service()
                .submit(.station(id: 12, slug: "s12", stars: 5, message: ""))
            XCTFail("An answer without the review should throw")
        } catch {
            XCTAssertTrue(error is ReviewError)
        }
    }

    // MARK: - The sheet's model

    private var sentReviews: [StationReview] = []

    private func model(count: Int = 47, average: Double = 4.11) -> StationReviewsModel {
        StationReviewsModel(
            station: station(count: count, average: average),
            client: ReviewStubProtocol.listClient(),
            service: ReviewStubProtocol.service(reportFailure: failures.record),
            onSent: { self.sentReviews.append($0) }
        )
    }

    private func station(count: Int, average: Double) -> Station {
        Station(
            id: 1, slug: "aripi-spre-cer-predici", title: "Aripi Spre Cer Predici",
            order: 0, thumbnailUrl: nil, totalListeners: nil, stationStreams: [],
            uptime: nil, nowPlaying: nil,
            reviewsStats: ReviewsStats(averageRating: average, numberOfReviews: count),
            stationType: nil, playlistItems: nil, hlsDvrStreamUrl: nil
        )
    }

    func test_the_sheet_shows_the_catalogs_rating_until_the_list_comes() async throws {
        let model = model()
        XCTAssertEqual(model.listing, .loading)
        XCTAssertNil(model.reviews)
        XCTAssertEqual(model.rating, .init(average: 4.11, count: 47))

        try ReviewStubProtocol.serveList(apiReviews)
        await model.load()

        XCTAssertEqual(model.reviews?.map(\.id), [2856, 2657, 2568])
        // The list's own figures: (5 + 5 + 1) / 3.
        XCTAssertEqual(model.rating.count, 3)
        XCTAssertEqual(model.rating.average, 11.0 / 3, accuracy: 0.001)
    }

    func test_a_list_that_failed_loads_again() async throws {
        let model = model()
        ReviewStubProtocol.failRequests(URLError(.notConnectedToInternet))
        await model.load()
        XCTAssertEqual(model.listing, .failed)
        XCTAssertEqual(model.rating, .init(average: 4.11, count: 47))

        ReviewStubProtocol.reset()
        try ReviewStubProtocol.serveList([])
        await model.load()
        XCTAssertEqual(model.listing, .loaded([]))
        XCTAssertEqual(model.rating, .init(average: 0, count: 0))
    }

    func test_a_sent_review_tops_the_list_in_place_of_the_listeners_earlier_one() async throws {
        let model = model()
        // The listener's earlier review of the station: the API keeps its id.
        try ReviewStubProtocol.serveList(apiReviews + [[
            "id": 4242, "stars": 2, "message": "Old",
            "created_at": "2026-01-01T10:00:00+00:00",
        ]])
        await model.load()
        XCTAssertEqual(model.reviews?.count, 4)

        await model.send(stars: 5, message: "  Mulțumim pentru predici!  ")

        XCTAssertEqual(model.sending, .sent)
        XCTAssertEqual(model.ownReview?.id, 4242)
        XCTAssertEqual(model.reviews?.map(\.id), [4242, 2856, 2657, 2568])
        XCTAssertEqual(model.reviews?.first?.message, "Mulțumim pentru predici!")
        XCTAssertEqual(model.rating.count, 4)
        XCTAssertEqual(model.rating.average, 16.0 / 4, accuracy: 0.001)
        XCTAssertEqual(sentReviews.map(\.id), [4242])
        let posted = try XCTUnwrap(ReviewStubProtocol.received.last)
        XCTAssertEqual(posted.method, "POST")
        XCTAssertEqual(posted.body["message"] as? String, "Mulțumim pentru predici!")
        XCTAssertEqual(posted.body["station_slug"] as? String, "aripi-spre-cer-predici")
    }

    func test_the_message_stays_optional_and_short() async throws {
        let model = model()
        await model.send(stars: 3, message: "   ")
        XCTAssertEqual(ReviewStubProtocol.received.last?.body["message"] as? String, "")
        XCTAssertEqual(model.sending, .sent)

        model.startWriting()
        XCTAssertEqual(model.sending, .idle)
        await model.send(stars: 3, message: String(repeating: "a", count: 700))
        let sent = try XCTUnwrap(ReviewStubProtocol.received.last?.body["message"] as? String)
        XCTAssertEqual(sent.count, StationReviewsModel.messageLimit)
    }

    func test_no_stars_sends_nothing() async {
        let model = model()
        await model.send(stars: 0, message: "Fără stele")
        await model.send(stars: 6, message: "Prea multe")
        XCTAssertTrue(ReviewStubProtocol.received.isEmpty)
        XCTAssertEqual(model.sending, .idle)
    }

    func test_a_review_not_sent_says_why_and_can_go_again() async throws {
        let model = model()
        ReviewStubProtocol.failRequests(URLError(.notConnectedToInternet))
        await model.send(stars: 5, message: "")
        XCTAssertEqual(model.sending, .failed(
            "Eroare de conexiune. Verifică internetul și încearcă din nou."
        ))
        XCTAssertNil(model.ownReview)
        XCTAssertTrue(sentReviews.isEmpty)

        ReviewStubProtocol.reset()
        ReviewStubProtocol.serve(status: 500, body: "{}")
        await model.send(stars: 5, message: "")
        XCTAssertEqual(model.sending, .failed(
            "A apărut o eroare la trimiterea recenziei. Încearcă din nou mai târziu."
        ))

        ReviewStubProtocol.reset()
        await model.send(stars: 5, message: "")
        XCTAssertEqual(model.sending, .sent)
    }

    func test_a_second_press_while_sending_sends_once() async {
        let model = model()
        ReviewStubProtocol.holdAnswers()
        let first = Task { await model.send(stars: 5, message: "") }
        let isSent = await eventually { ReviewStubProtocol.received.count == 1 }
        XCTAssertTrue(isSent)
        XCTAssertEqual(model.sending, .sending)

        await model.send(stars: 5, message: "")
        ReviewStubProtocol.releaseAnswers()
        await first.value

        XCTAssertEqual(ReviewStubProtocol.received.count, 1)
        XCTAssertEqual(model.sending, .sent)
    }

    // MARK: - The form's stars

    func test_the_stars_light_up_to_the_chosen_or_faintly_to_the_focused() {
        XCTAssertEqual((1...5).map { StarLook.of($0, chosen: 3, focused: 5) },
                       [.lit, .lit, .lit, .off, .off])
        XCTAssertEqual((1...5).map { StarLook.of($0, chosen: 0, focused: 2) },
                       [.preview, .preview, .off, .off, .off])
        XCTAssertEqual((1...5).map { StarLook.of($0, chosen: 0, focused: nil) },
                       [.off, .off, .off, .off, .off])
        XCTAssertEqual(StarLook.caption(chosen: 0), "Selectează o evaluare")
        XCTAssertEqual(StarLook.caption(chosen: 4), "4 din 5 stele")
    }

    // MARK: - The menu row

    func test_recenzii_is_a_row_of_the_menu_under_settings() {
        XCTAssertTrue(HomeControl.reviews.isInMenu)
        XCTAssertTrue(HomeControl.reviews.isInCorner)
        // Back from the screensaver over it: Settings, the menu opens again.
        XCTAssertEqual(
            HomeControl.restored(.reviews, hasButtons: true, hasScrubber: false),
            .settings
        )
    }

    func test_the_row_shows_the_stations_average() {
        XCTAssertEqual(
            StationReviewsMenuRow.detail(station(count: 47, average: 4.11)), "★ 4,1"
        )
        XCTAssertNil(StationReviewsMenuRow.detail(station(count: 0, average: 0)))
    }
}
