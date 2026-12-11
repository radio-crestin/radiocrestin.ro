import XCTest
@testable import RadioCrestinTV

/// "Raportează versurile": the report the sheet sends to the API
/// (`/songs/<id>/lyrics/report/`), and the sheet's steps: a pick sends it
/// once, a failure waits for "Încearcă din nou". Every request goes to
/// `ReviewStubProtocol`, which answers any path of its unreachable host.
@MainActor
final class LyricsReportTests: XCTestCase {

    private let failures = ReportedFailures()
    private let song = LyricsReportSong(
        songId: 990003, stationId: 12, title: "Har", artist: "Corul Elim"
    )

    override func tearDown() {
        ReviewStubProtocol.reset()
    }

    private func service() -> LyricsReportService {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [ReviewStubProtocol.self]
        return LyricsReportService(
            session: URLSession(configuration: configuration),
            baseURL: ReviewStubProtocol.baseURL,
            deviceId: { "test-device" },
            appVersion: "1.6.3",
            reportFailure: failures.record
        )
    }

    private func onlyRequest() throws -> ReviewStubProtocol.Request {
        let received = ReviewStubProtocol.received
        XCTAssertEqual(received.count, 1)
        return try XCTUnwrap(received.first)
    }

    // MARK: - The request

    func test_a_report_is_a_json_post_to_the_songs_report() async throws {
        let taken = await service().send(.otherSong, about: song)

        XCTAssertTrue(taken)
        let request = try onlyRequest()
        XCTAssertEqual(
            request.url.absoluteString,
            "\(ReviewStubProtocol.baseURL)/songs/990003/lyrics/report/"
        )
        XCTAssertEqual(request.method, "POST")
        XCTAssertEqual(request.headers["Content-Type"], "application/json")
        XCTAssertEqual(request.headers["Accept"], "application/json")
        XCTAssertEqual(request.body.count, 5)
        XCTAssertEqual(request.body["reason"] as? String, "other_song")
        XCTAssertEqual(request.body["device_id"] as? String, "test-device")
        XCTAssertEqual(request.body["station_id"] as? Int, 12)
        XCTAssertEqual(request.body["platform"] as? String, "apple_tv")
        XCTAssertEqual(request.body["app_version"] as? String, "1.6.3")
        XCTAssertTrue(failures.all.isEmpty)
    }

    /// The backend's `LyricsReportReason` values, in the sheet's order.
    func test_the_reasons_are_the_apis_in_the_sheets_order() {
        XCTAssertEqual(LyricsReportReason.allCases.map(\.rawValue),
                       ["other_song", "out_of_sync", "typos", "other"])
        XCTAssertEqual(LyricsReportReason.allCases.map(\.title), [
            "Sunt versurile altei melodii",
            "Nu se potrivesc cu momentul cântat",
            "Au greșeli în text",
            "Altceva",
        ])
    }

    func test_a_station_without_an_id_is_left_out() async throws {
        let noStation = LyricsReportSong(songId: 7, stationId: 0, title: "Har", artist: "")

        _ = await service().send(.typos, about: noStation)

        let request = try onlyRequest()
        XCTAssertNil(request.body["station_id"])
        XCTAssertEqual(request.body["reason"] as? String, "typos")
    }

    func test_an_http_error_is_reported_with_the_song_never_the_device() async throws {
        ReviewStubProtocol.serve(status: 429, body: #"{"error": "rate limited"}"#)

        let taken = await service().send(.outOfSync, about: song)

        XCTAssertFalse(taken)
        let failure = try XCTUnwrap(failures.all.first)
        XCTAssertEqual(failures.all.count, 1)
        XCTAssertEqual(failure.context, "lyrics_report")
        guard case LyricsReportError.http(429) = failure.error else {
            return XCTFail("\(failure.error)")
        }
        XCTAssertEqual(failure.extra["song_id"] as? Int, 990003)
        XCTAssertEqual(failure.extra["station_id"] as? Int, 12)
        XCTAssertEqual(failure.extra["reason"] as? String, "out_of_sync")
        XCTAssertFalse(failure.extra.values.contains { "\($0)" == "test-device" })
    }

    func test_the_api_out_of_reach_is_a_failure() async {
        ReviewStubProtocol.failRequests(URLError(.notConnectedToInternet))

        let taken = await service().send(.other, about: song)

        XCTAssertFalse(taken)
        XCTAssertEqual(failures.all.count, 1)
    }

    /// The song is taken when the row is pressed: the station's next song
    /// does not change what the sheet reports.
    func test_the_song_reported_is_the_stations_song_when_the_sheet_opens() throws {
        let saved = """
            {"id": 12, "slug": "elim", "title": "Radio Elim", "order": 0,
             "station_streams": [],
             "now_playing": {"id": 3, "timestamp": "2026-12-11T10:00:00Z",
               "song": {"id": 990003, "name": "Har", "thumbnail_url": null,
                        "has_lyrics": true,
                        "artist": {"id": 4, "name": "Corul Elim", "thumbnail_url": null}}}}
            """
        let station = try JSONDecoder().decode(Station.self, from: Data(saved.utf8))

        XCTAssertEqual(LyricsReportSong(station: station), song)
    }

    // MARK: - The sheet's steps

    func test_a_pick_sends_the_report_once_and_thanks() async {
        let flow = LyricsReportFlow(song: song, service: service())
        ReviewStubProtocol.holdAnswers()

        let sending = Task { await flow.send(.typos) }
        let isSending = await eventually { flow.step == .sending(.typos) }
        XCTAssertTrue(isSending)
        // A second press while it is on its way sends nothing more.
        await flow.send(.other)
        let hasArrived = await eventually { ReviewStubProtocol.received.count == 1 }
        XCTAssertTrue(hasArrived)
        ReviewStubProtocol.releaseAnswers()
        await sending.value

        XCTAssertEqual(flow.step, .sent)
        XCTAssertEqual(ReviewStubProtocol.received.count, 1)
        XCTAssertEqual(ReviewStubProtocol.received.first?.body["reason"] as? String, "typos")
        // Sent, it stays sent.
        await flow.send(.other)
        XCTAssertEqual(ReviewStubProtocol.received.count, 1)
    }

    func test_a_failure_waits_and_a_retry_sends_the_same_reason() async {
        let flow = LyricsReportFlow(song: song, service: service())
        ReviewStubProtocol.serve(status: 500, body: "{}")

        await flow.send(.outOfSync)
        XCTAssertEqual(flow.step, .failed(.outOfSync))

        ReviewStubProtocol.serve(status: 201, body: #"{"status": "ok", "created": true}"#)
        ReviewStubProtocol.holdAnswers()
        let retrying = Task { await flow.retry() }
        let isRetrying = await eventually { flow.step == .retrying(.outOfSync) }
        XCTAssertTrue(isRetrying)
        // A pick meanwhile sends nothing more.
        await flow.send(.other)
        ReviewStubProtocol.releaseAnswers()
        await retrying.value

        XCTAssertEqual(flow.step, .sent)
        XCTAssertEqual(ReviewStubProtocol.received.map { $0.body["reason"] as? String },
                       ["out_of_sync", "out_of_sync"])
    }

    func test_a_retry_before_any_failure_does_nothing() async {
        let flow = LyricsReportFlow(song: song, service: service())

        await flow.retry()

        XCTAssertEqual(flow.step, .choosing)
        XCTAssertTrue(ReviewStubProtocol.received.isEmpty)
    }

    // MARK: - The menu row

    func test_the_row_is_in_the_settings_menu_and_gives_the_focus_back_to_settings() {
        XCTAssertTrue(HomeControl.reportLyrics.isInMenu)
        XCTAssertTrue(HomeControl.reportLyrics.isInCorner)
        XCTAssertEqual(
            HomeControl.restored(.reportLyrics, hasButtons: true, hasScrubber: false),
            .settings
        )
    }
}
