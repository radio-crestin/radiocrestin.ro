import Foundation
@testable import RadioCrestinTV

/// Answers the app's REST calls without the network: `/stations` with the
/// catalog a test serves, `/stations-metadata` with the payload it serves
/// (none by default), the private-station endpoint with an empty list,
/// the song history and the playlist it serves (404 by default), anything
/// else with 404. Or every request with one answer: the maintenance notice
/// (`serveMaintenance`) or a server fault (`answerEverything`).
/// Notes every URL asked for.
final class StubAPIProtocol: URLProtocol {
    private static let lock = NSLock()
    private static var stationsBody = Data()
    private static var metadataBody = emptyMetadata
    /// The payload for `/stations-metadata` asked about a moment at or
    /// before `until` (Unix seconds), when a test serves one.
    private static var pastMetadata: (until: Int, body: Data)?
    private static var historyBody: Data?
    /// The history of a range, by its `from_timestamp` (Unix seconds).
    private static var historyRanges: [Int: Data] = [:]
    private static var playlistBody: Data?
    private static var requests: [URL] = []
    private static var latency: TimeInterval = 0
    private static var unreachablePaths: Set<String> = []
    private static var everything: Answer?

    /// One answer to any request.
    struct Answer {
        var status: Int
        var headers: [String: String] = [:]
        var body = Data()
    }

    /// The API's answer to a GET while the servers are under maintenance,
    /// as Cloudflare sends it (2026-12-12).
    static let maintenanceAnswer = Answer(
        status: 404,
        headers: [
            "Content-Type": "application/json; charset=utf-8",
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "no-store",
            "Retry-After": "300",
            "X-Maintenance": "radio_crestin_api",
        ],
        body: Data(maintenanceBody.utf8)
    )

    static let maintenanceBody = #"""
        {"error":"maintenance","message":"Serverele Radio Creștin sunt în mentenanță. Posturile vor reveni în curând — îți mulțumim pentru răbdare.","messages":{"ro":"Serverele Radio Creștin sunt în mentenanță. Posturile vor reveni în curând — îți mulțumim pentru răbdare.","en":"Radio Crestin's servers are under maintenance. The stations will be back shortly — thank you for your patience."},"retry_after_seconds":300,"until":null,"data":null,"errors":[{"message":"Serverele Radio Creștin sunt în mentenanță. Posturile vor reveni în curând — îți mulțumim pentru răbdare.","extensions":{"code":"SERVICE_UNAVAILABLE","maintenance":true,"retry_after_seconds":300,"until":null}}],"data-maintenance-page":true}
        """#

    /// Answers every request with the maintenance notice, or with `false`,
    /// as before.
    static func serveMaintenance(_ isOn: Bool = true) {
        answerEverything(with: isOn ? maintenanceAnswer : nil)
    }

    /// Answers every request with `answer`; nil answers each as before.
    static func answerEverything(with answer: Answer?) {
        lock.withLock { everything = answer }
    }

    private static let emptyMetadata =
        Data(#"{"data":{"stations_metadata":[]}}"#.utf8)

    /// A repository whose requests this stub answers.
    static func repository() -> StationRepository {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubAPIProtocol.self]
        return StationRepository(
            client: RestClient(session: URLSession(configuration: configuration))
        )
    }

    /// Serves `/stations` with `catalog`, and with `groups` as its
    /// categories (`station_groups`), none by default.
    static func serve(
        _ catalog: [Station],
        groups: [StationGroup] = []
    ) throws {
        let stations = try JSONSerialization.jsonObject(
            with: JSONEncoder().encode(catalog)
        )
        let stationGroups = try JSONSerialization.jsonObject(
            with: JSONEncoder().encode(groups)
        )
        let body = try JSONSerialization.data(withJSONObject: [
            "data": ["stations": stations, "station_groups": stationGroups],
        ])
        lock.withLock { stationsBody = body }
    }

    /// Serves `/stations-metadata` entries, each shaped as the API sends
    /// one: `id`, `uptime`, `now_playing`.
    static func serveMetadata(_ entries: [[String: Any]]) throws {
        let body = try JSONSerialization.data(
            withJSONObject: ["data": ["stations_metadata": entries]]
        )
        lock.withLock { metadataBody = body }
    }

    /// Serves `/stations-metadata` asked about a moment at or before
    /// `until` (its `timestamp`, Unix seconds) with `entries`: the songs
    /// that played then. Later moments get the `serveMetadata` payload.
    static func servePastMetadata(
        _ entries: [[String: Any]],
        until: Date
    ) throws {
        let body = try JSONSerialization.data(
            withJSONObject: ["data": ["stations_metadata": entries]]
        )
        lock.withLock {
            pastMetadata = (Int(until.timeIntervalSince1970), body)
        }
    }

    /// Serves `/stations-metadata-history` with `entries`, oldest first as
    /// the API sends them, each with `timestamp` and `song`.
    static func serveHistory(_ entries: [[String: Any]]) throws {
        let body = try JSONSerialization.data(withJSONObject: [
            "data": ["stations_metadata_history": ["history": entries]],
        ])
        lock.withLock { historyBody = body }
    }

    /// Serves `/stations-metadata-history` asked for the range starting at
    /// `from` (its `from_timestamp`) with `entries`, shaped as for
    /// `serveHistory`. Other ranges get the `serveHistory` payload.
    static func serveHistory(_ entries: [[String: Any]], from: Date) throws {
        let body = try JSONSerialization.data(withJSONObject: [
            "data": ["stations_metadata_history": ["history": entries]],
        ])
        lock.withLock {
            historyRanges[Int(from.timeIntervalSince1970)] = body
        }
    }

    /// Serves `/station-playlist` (404 by default): `items` as the
    /// playlist of the station `slug`.
    static func servePlaylist(
        _ items: [PlaylistItem],
        id: Int,
        slug: String
    ) throws {
        let entries = try JSONSerialization.jsonObject(
            with: JSONEncoder().encode(items)
        )
        let body = try JSONSerialization.data(withJSONObject: [
            "data": ["stations": [
                ["id": id, "slug": slug, "playlist_items": entries],
            ]],
        ])
        lock.withLock { playlistBody = body }
    }

    /// Answers every request `seconds` late, so a test can act while a
    /// sync waits for the API.
    static func answer(after seconds: TimeInterval) {
        lock.withLock { latency = seconds }
    }

    /// Fails the requests to `path` (e.g. `/api/v1/stations-metadata`) as
    /// with the API out of reach, or with `false`, answers them again.
    static func setUnreachable(_ path: String, _ unreachable: Bool = true) {
        lock.withLock {
            if unreachable {
                unreachablePaths.insert(path)
            } else {
                unreachablePaths.remove(path)
            }
        }
    }

    /// Every URL asked for since the last `reset()`, in order.
    static var requestedURLs: [URL] {
        lock.withLock { requests }
    }

    static func reset() {
        lock.withLock {
            stationsBody = Data()
            metadataBody = emptyMetadata
            pastMetadata = nil
            historyBody = nil
            historyRanges = [:]
            playlistBody = nil
            requests = []
            latency = 0
            unreachablePaths = []
            everything = nil
        }
    }

    override class func canInit(with request: URLRequest) -> Bool { true }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest {
        request
    }

    override func startLoading() {
        guard let url = request.url else {
            client?.urlProtocol(self, didFailWithError: URLError(.badURL))
            return
        }
        let delay = Self.lock.withLock {
            Self.requests.append(url)
            return Self.latency
        }
        guard delay > 0 else {
            answer(url)
            return
        }
        DispatchQueue.global().asyncAfter(deadline: .now() + delay) {
            self.answer(url)
        }
    }

    override func stopLoading() {}

    private func answer(_ url: URL) {
        guard !Self.lock.withLock({ Self.unreachablePaths.contains(url.path) })
        else {
            client?.urlProtocol(
                self, didFailWithError: URLError(.notConnectedToInternet)
            )
            return
        }
        let answer = Self.lock.withLock { Self.everything }
            ?? Self.response(for: url)
        let response = HTTPURLResponse(
            url: url, statusCode: answer.status, httpVersion: "HTTP/1.1",
            headerFields: answer.headers
        )
        if let response {
            client?.urlProtocol(
                self, didReceive: response, cacheStoragePolicy: .notAllowed
            )
        }
        client?.urlProtocol(self, didLoad: answer.body)
        client?.urlProtocolDidFinishLoading(self)
    }

    private static func response(for url: URL) -> Answer {
        let (status, body) = routed(url)
        return Answer(
            status: status,
            headers: ["Content-Type": "application/json"],
            body: body
        )
    }

    private static func routed(_ url: URL) -> (Int, Data) {
        switch url.path {
        case "/api/v1/stations":
            return (200, lock.withLock { stationsBody })
        case "/api/v1/stations-metadata":
            let moment = URLComponents(url: url, resolvingAgainstBaseURL: false)?
                .queryItems?.first { $0.name == "timestamp" }?.value
                .flatMap { Int($0) }
            return (200, lock.withLock {
                if let past = pastMetadata, let moment, moment <= past.until {
                    return past.body
                }
                return metadataBody
            })
        case "/api/v1/private-stations":
            return (200, Data(#"{"data":{"stations":[]}}"#.utf8))
        case "/api/v1/station-playlist":
            return lock.withLock { playlistBody }
                .map { (200, $0) } ?? (404, Data("{}".utf8))
        case "/api/v1/stations-metadata-history":
            let from = URLComponents(url: url, resolvingAgainstBaseURL: false)?
                .queryItems?.first { $0.name == "from_timestamp" }?.value
                .flatMap { Int($0) }
            return lock.withLock { from.flatMap { historyRanges[$0] } ?? historyBody }
                .map { (200, $0) } ?? (404, Data("{}".utf8))
        default:
            return (404, Data("{}".utf8))
        }
    }
}
