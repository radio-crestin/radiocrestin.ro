import XCTest
@testable import RadioCrestinTV

/// Telling the API's maintenance answer from every other failure, and what
/// a station keeps of itself meanwhile: its streams without HLS, and none
/// of its live data on screen.
final class MaintenanceNoticeTests: XCTestCase {

    private static let romanian = "Serverele Radio Creștin sunt în mentenanță. "
        + "Posturile vor reveni în curând — îți mulțumim pentru răbdare."

    private func notice(
        _ status: Int,
        header: String? = nil,
        _ json: String
    ) -> MaintenanceNotice? {
        MaintenanceNotice(
            status: status, maintenanceHeader: header, body: Data(json.utf8)
        )
    }

    // MARK: - On screen

    /// The owner's words: the API's say the stations will be back, while
    /// they play on.
    @MainActor
    func test_the_screens_show_the_apps_own_notice_not_the_apis() {
        XCTAssertEqual(MaintenanceBanner.title, "Radio Creștin este în mentenanță")
        XCTAssertEqual(
            MaintenanceBanner.message,
            "De obicei, posturile se aud în continuare, dar unele părți "
                + "ale aplicației s-ar putea să nu funcționeze o vreme."
        )
    }

    // MARK: - Detection

    func test_the_live_maintenance_answer_is_maintenance_in_romanian() {
        let found = MaintenanceNotice(
            status: 404,
            maintenanceHeader: "radio_crestin_api",
            body: Data(StubAPIProtocol.maintenanceBody.utf8)
        )
        XCTAssertEqual(found?.text, Self.romanian)
    }

    func test_the_romanian_message_wins_over_the_default_one() {
        let found = notice(404, #"""
            {"error":"maintenance","message":"Default","messages":{"en":"English","ro":"Română"}}
            """#)
        XCTAssertEqual(found?.text, "Română")
    }

    func test_without_a_romanian_message_the_default_one_shows() {
        let found = notice(404, #"{"error":"maintenance","message":"Revenim","messages":{"en":"Back soon"}}"#)
        XCTAssertEqual(found?.text, "Revenim")
    }

    func test_without_any_message_the_built_in_text_shows() {
        XCTAssertEqual(notice(404, #"{"error":"maintenance"}"#)?.text, Self.romanian)
    }

    func test_a_graphql_error_marked_maintenance_is_maintenance() {
        let found = notice(200, #"""
            {"data":null,"errors":[{"message":"În mentenanță","extensions":{"maintenance":true}}]}
            """#)
        XCTAssertEqual(found?.text, "În mentenanță")
    }

    func test_a_405_with_the_maintenance_header_is_maintenance() {
        XCTAssertEqual(notice(405, header: "radio_crestin_api", "")?.text, Self.romanian)
    }

    func test_a_405_without_the_header_is_not() {
        XCTAssertNil(notice(405, ""))
    }

    func test_ordinary_failures_are_not_maintenance() {
        XCTAssertNil(notice(404, "{}"), "an unknown path")
        XCTAssertNil(notice(404, #"{"error":"not_found"}"#))
        XCTAssertNil(notice(500, ""), "a server fault without the notice")
        XCTAssertNil(notice(503, "<html>Service Unavailable</html>"))
        XCTAssertNil(notice(502, #"{"errors":[{"message":"x","extensions":{"maintenance":false}}]}"#))
    }

    func test_only_the_maintenance_answer_has_a_notice_among_errors() {
        let maintenance = APIError.maintenance(MaintenanceNotice())
        XCTAssertEqual(APIError.maintenanceNotice(of: maintenance), MaintenanceNotice())
        XCTAssertNil(APIError.maintenanceNotice(of: APIError.http(503)))
        XCTAssertNil(APIError.maintenanceNotice(of: URLError(.timedOut)))
        XCTAssertNil(APIError.maintenanceNotice(of: URLError(.notConnectedToInternet)))
    }

    // MARK: - Through the REST client

    override func tearDown() {
        StubAPIProtocol.reset()
    }

    private func catalogError() async -> Error? {
        do {
            _ = try await StubAPIProtocol.repository().fetchCatalog()
            return nil
        } catch {
            return error
        }
    }

    func test_the_client_reports_the_maintenance_answer_as_maintenance() async {
        StubAPIProtocol.serveMaintenance()

        let error = await catalogError()

        XCTAssertEqual(APIError.maintenanceNotice(of: error ?? APIError.empty)?.text, Self.romanian)
    }

    func test_the_client_reports_a_405_with_the_header_as_maintenance() async {
        StubAPIProtocol.answerEverything(with: .init(
            status: 405, headers: ["X-Maintenance": "radio_crestin_api"]
        ))

        let error = await catalogError()

        XCTAssertNotNil(APIError.maintenanceNotice(of: error ?? APIError.empty))
    }

    func test_the_client_reports_a_server_fault_as_such() async {
        StubAPIProtocol.answerEverything(with: .init(
            status: 503, body: Data("Service Unavailable".utf8)
        ))

        let error = await catalogError()

        guard case APIError.http(503)? = error else {
            return XCTFail("got \(String(describing: error))")
        }
    }

    // MARK: - The station meanwhile

    private func station(_ streams: [StationStream]) -> Station {
        Station(
            id: 1, slug: "s", title: "S", order: 0, thumbnailUrl: "https://cdn/s.jpg",
            totalListeners: 70,
            stationStreams: streams,
            uptime: Uptime(isUp: false, timestamp: nil),
            nowPlaying: NowPlaying(
                id: 1, timestamp: nil,
                song: Song(id: 1, name: "Psalmul 23", thumbnailUrl: nil, artist: nil)
            ),
            reviewsStats: ReviewsStats(averageRating: 4.5, numberOfReviews: 12),
            stationType: nil, playlistItems: nil, hlsDvrStreamUrl: nil
        )
    }

    private let hls = StationStream(
        order: 0, type: "HLS",
        streamUrl: "https://hls.radiocrestin.ro/hls/s/index.m3u8"
    )
    private let original = StationStream(
        order: 1, type: "direct_stream", streamUrl: "https://radio.example/s.mp3"
    )
    private let proxy = StationStream(
        order: 2, type: "PROXY", streamUrl: "https://proxy.radio-crestin.com/s"
    )

    func test_streams_keep_the_api_order_outside_maintenance() {
        let streams = station([proxy, original, hls]).liveStreams(skippingHls: false)
        XCTAssertEqual(streams, [hls, original, proxy])
    }

    func test_under_maintenance_a_station_starts_on_its_next_stream() {
        let streams = station([proxy, original, hls]).liveStreams(skippingHls: true)
        XCTAssertEqual(streams, [original, proxy])
    }

    func test_a_station_with_hls_alone_keeps_it_under_maintenance() {
        XCTAssertEqual(station([hls]).liveStreams(skippingHls: true), [hls])
    }

    func test_without_live_data_a_station_keeps_what_plays_it() {
        let full = station([hls, original])

        let shown = full.withoutLiveData

        XCTAssertNil(shown.nowPlaying)
        XCTAssertNil(shown.totalListeners)
        XCTAssertNil(shown.uptime)
        XCTAssertNil(shown.reviewsStats)
        XCTAssertEqual(shown.songTitle, "")
        XCTAssertTrue(shown.isUp, "no offline marker")
        XCTAssertEqual(shown.averageRating, 0)
        XCTAssertEqual(shown.stationStreams, full.stationStreams)
        XCTAssertEqual(shown.thumbnailUrl, full.thumbnailUrl)
        XCTAssertEqual(shown.title, full.title)
    }
}
