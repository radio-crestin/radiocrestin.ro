import XCTest
@testable import RadioCrestinTV

/// The Apple TV app shows a station only where the station allowed it:
/// its `platforms` list `apple_tv` (App Store guideline 5.2.3). A station
/// from an API that predates the field shows, as before.
@MainActor
final class StationPlatformsTests: XCTestCase {

    // MARK: - The field

    /// A station as the API sends it, with `platforms` set to the JSON
    /// `platforms`, or without the key when nil.
    private func decode(platforms: String?) throws -> Station {
        let field = platforms.map { #", "platforms": \#($0)"# } ?? ""
        let json = #"""
        {"id": 1, "slug": "r", "title": "R", "order": 0, "station_streams": []\#(field)}
        """#
        return try JSONDecoder().decode(Station.self, from: Data(json.utf8))
    }

    func test_platforms_decode_when_present() throws {
        let station = try decode(platforms: #"["web", "apple_tv"]"#)
        XCTAssertEqual(station.platforms, ["web", "apple_tv"])
    }

    func test_platforms_are_nil_when_missing_or_null() throws {
        XCTAssertNil(try decode(platforms: nil).platforms)
        XCTAssertNil(try decode(platforms: "null").platforms)
    }

    func test_a_station_shows_only_where_it_allowed_the_apple_tv() throws {
        XCTAssertTrue(try decode(platforms: #"["ios", "apple_tv"]"#).showsOnAppleTV)
        XCTAssertFalse(try decode(platforms: #"["web", "ios", "android_tv"]"#).showsOnAppleTV)
        XCTAssertFalse(try decode(platforms: "[]").showsOnAppleTV)
    }

    func test_a_station_without_platforms_shows() throws {
        XCTAssertTrue(try decode(platforms: nil).showsOnAppleTV)
        XCTAssertTrue(try decode(platforms: "null").showsOnAppleTV)
    }

    /// The catalog saved for the next launch keeps them.
    func test_platforms_survive_the_saved_catalog() throws {
        let saved = try JSONEncoder().encode(
            StationCatalog(stations: [station(1, platforms: ["web"])])
        )
        let loaded = try JSONDecoder().decode(StationCatalog.self, from: saved)
        XCTAssertEqual(loaded.stations.first?.platforms, ["web"])
    }

    // MARK: - The API's lists

    func test_the_catalog_leaves_out_the_stations_hidden_on_apple_tv() async throws {
        let catalog = try await PlatformsStub.repository().fetchCatalog()

        XCTAssertEqual(catalog.stations.map(\.slug), ["tv", "old"])
        XCTAssertEqual(catalog.groups.map(\.slug), ["web-only"])
    }

    func test_the_private_stations_leave_out_those_hidden_on_apple_tv() async throws {
        let stations = try await PlatformsStub.repository()
            .fetchPrivateStations(deviceId: "device")

        XCTAssertEqual(stations.map(\.slug), ["tv", "old"])
    }

    // MARK: - The app

    /// Hidden from the rows, the categories, the favorites, the recents
    /// and next / previous, even with a song from `/stations-metadata`,
    /// and from the catalog saved for the next launch. Its favorite is
    /// kept, for the day it allows the Apple TV.
    func test_a_station_hidden_on_apple_tv_shows_nowhere_in_the_app() async throws {
        let suite = "StationPlatformsTests.\(UUID().uuidString)"
        let cacheURL = FileManager.default.temporaryDirectory
            .appendingPathComponent("\(suite).json")
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            try? FileManager.default.removeItem(at: cacheURL)
            StubAPIProtocol.reset()
        }
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defaults.set(["s2", "s1"], forKey: "tv.favoriteSlugs")
        defaults.set(["s2"], forKey: "tv.recentSlugs")
        let launch = {
            AppState(
                repository: StubAPIProtocol.repository(),
                defaults: defaults,
                catalogCache: StationCatalogCache(fileURL: cacheURL),
                reportListening: { _, _ in }
            )
        }
        try StubAPIProtocol.serve(
            [
                station(1, platforms: ["web", "apple_tv"]),
                station(2, platforms: ["web", "ios"]),
                station(3, platforms: nil),
            ],
            groups: [group(1, "general", [1, 2, 3]), group(2, "copii", [2])]
        )
        try StubAPIProtocol.serveMetadata([1, 2, 3].map(playing))
        let appState = launch()

        await appState.loadStations()
        await appState.enqueueSync(.periodic)

        XCTAssertEqual(appState.stations.map(\.id), [1, 3])
        let rows = appState.homeShelves
        XCTAssertFalse(rows.contains { $0.id == .group(2) })
        XCTAssertFalse(rows.contains { $0.stations.contains { $0.id == 2 } })
        XCTAssertEqual(appState.favorites.slugs, ["s2", "s1"])
        XCTAssertEqual(appState.displayedStations(in: .favorites).map(\.id), [1])
        XCTAssertNil(appState.lastPlayedStation)
        let first = try XCTUnwrap(appState.stations.first)
        XCTAssertEqual(appState.nextStation(after: first)?.id, 3)
        XCTAssertEqual(appState.previousStation(before: first)?.id, 3)
        XCTAssertEqual(launch().stations.map(\.id), [1, 3])
    }

    // MARK: - Helpers

    private func station(_ id: Int, platforms: [String]?) -> Station {
        Station(
            id: id, slug: "s\(id)", title: "S\(id)", order: id,
            thumbnailUrl: nil, totalListeners: 10,
            stationStreams: [
                StationStream(order: 0, type: "MP3",
                              streamUrl: "https://x/s\(id).mp3"),
            ],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: nil, reviewsStats: nil,
            platforms: platforms,
            stationType: nil, playlistItems: nil, hlsDvrStreamUrl: nil
        )
    }

    private func group(_ id: Int, _ slug: String, _ stationIds: [Int]) -> StationGroup {
        StationGroup(
            id: id, slug: slug, name: slug.capitalized, order: id,
            memberships: stationIds.map { .init(stationId: $0) }
        )
    }

    /// A `/stations-metadata` entry giving station `id` a song.
    private func playing(_ id: Int) -> [String: Any] {
        [
            "id": id,
            "uptime": ["is_up": true],
            "now_playing": [
                "timestamp": ISO8601DateFormatter().string(from: Date()),
                "listeners": 5,
                "song": ["id": id, "name": "Song \(id)"],
            ],
        ]
    }
}

/// Answers every request with the same three stations, as `/stations` and
/// `/private-stations` send them (one envelope): one the Apple TV may show,
/// one it may not, one from before `platforms`.
private final class PlatformsStub: URLProtocol {
    static func repository() -> StationRepository {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [PlatformsStub.self]
        return StationRepository(
            client: RestClient(session: URLSession(configuration: configuration))
        )
    }

    private static let body = Data(#"""
    {"data": {
      "stations": [
        {"id": 1, "slug": "tv", "title": "TV", "order": 0,
         "station_streams": [], "platforms": ["web", "apple_tv"]},
        {"id": 2, "slug": "web", "title": "Web", "order": 1,
         "station_streams": [], "platforms": ["web", "ios"]},
        {"id": 3, "slug": "old", "title": "Old", "order": 2,
         "station_streams": []}
      ],
      "station_groups": [
        {"id": 1, "slug": "web-only", "name": "Web", "order": 0,
         "station_to_station_groups": [{"station_id": 2}]}
      ]
    }}
    """#.utf8)

    override class func canInit(with request: URLRequest) -> Bool { true }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest {
        request
    }

    override func startLoading() {
        guard let url = request.url,
              let response = HTTPURLResponse(
                  url: url, statusCode: 200, httpVersion: "HTTP/1.1",
                  headerFields: ["Content-Type": "application/json"]
              )
        else { return }
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Self.body)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}
