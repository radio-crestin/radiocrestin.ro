import Foundation
@testable import RadioCrestinTV

/// Answers the reviews API without the network, as the API does: 200 with
/// `data.submit_review` (naming the review it took, id 4242) or
/// `data.delete_review` reporting success, unless a test serves another
/// answer; a station's list (`GET /reviews`) with what a test serves, else
/// 404. Notes every request with its JSON body.
///
/// It answers every request its session sends, whatever the host, and the
/// tests point the service at a host that cannot resolve: no review can
/// reach the real API.
final class ReviewStubProtocol: URLProtocol {
    struct Request {
        let url: URL
        let method: String?
        let headers: [String: String]
        let body: [String: Any]
    }

    /// A host that never resolves (RFC 2606).
    static let baseURL = "https://reviews.invalid/api/v1"

    private static let lock = NSLock()
    private static var requests: [Request] = []
    private static var status = 200
    private static var answer: Data?
    private static var listBody: Data?
    private static var failure: URLError?
    private static var isHolding = false
    private static var held: [ReviewStubProtocol] = []

    /// A review service whose requests this stub answers, on behalf of
    /// `test-device`, reporting failures to `reportFailure`.
    static func service(
        reportFailure: @escaping ReviewService.FailureReporter = { _, _, _ in }
    ) -> ReviewService {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [ReviewStubProtocol.self]
        return ReviewService(
            session: URLSession(configuration: configuration),
            baseURL: baseURL,
            userIdentifier: { "test-device" },
            reportFailure: reportFailure
        )
    }

    /// A list client whose requests this stub answers.
    static func listClient() -> StationReviewsClient {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [ReviewStubProtocol.self]
        return StationReviewsClient(
            session: URLSession(configuration: configuration),
            baseURL: baseURL
        )
    }

    /// Answers a station's list (`GET /reviews`) with `reviews`, shaped as
    /// the API sends them.
    static func serveList(_ reviews: [[String: Any]]) throws {
        let body = try JSONSerialization.data(
            withJSONObject: ["data": ["reviews": reviews]]
        )
        lock.withLock { listBody = body }
    }

    /// Answers with `status` and `body` instead of a success.
    static func serve(status: Int, body: String) {
        lock.withLock {
            self.status = status
            answer = Data(body.utf8)
        }
    }

    /// Fails the requests as with the API out of reach.
    static func failRequests(_ error: URLError) {
        lock.withLock { failure = error }
    }

    /// Holds every answer until `releaseAnswers()`, as an API slow to
    /// answer.
    static func holdAnswers() {
        lock.withLock { isHolding = true }
    }

    /// Gives the answers held, and answers at once from then on.
    static func releaseAnswers() {
        let waiting = lock.withLock {
            isHolding = false
            defer { held = [] }
            return held
        }
        waiting.forEach { $0.answer() }
    }

    /// Every request since the last `reset()`, in order.
    static var received: [Request] {
        lock.withLock { requests }
    }

    static func reset() {
        releaseAnswers()
        lock.withLock {
            requests = []
            status = 200
            answer = nil
            listBody = nil
            failure = nil
        }
    }

    override class func canInit(with request: URLRequest) -> Bool { true }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest {
        request
    }

    /// The request's JSON body, which a success echoes.
    private var sentBody: [String: Any] = [:]

    override func startLoading() {
        guard let url = request.url else {
            client?.urlProtocol(self, didFailWithError: URLError(.badURL))
            return
        }
        let data = request.httpBody ?? request.httpBodyStream.map(Self.read) ?? Data()
        let body = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        sentBody = body ?? [:]
        let isHeld = Self.lock.withLock {
            Self.requests.append(Request(
                url: url,
                method: request.httpMethod,
                headers: request.allHTTPHeaderFields ?? [:],
                body: body ?? [:]
            ))
            if Self.isHolding { Self.held.append(self) }
            return Self.isHolding
        }
        if !isHeld { answer() }
    }

    /// Answers the request: the failure or the answer a test serves, else
    /// the API's success.
    private func answer() {
        guard let url = request.url else { return }
        var (status, served, failure) = Self.lock.withLock {
            (Self.status, Self.answer, Self.failure)
        }
        if let failure {
            client?.urlProtocol(self, didFailWithError: failure)
            return
        }
        if request.httpMethod == "GET", served == nil {
            let list = Self.lock.withLock { Self.listBody }
            status = list == nil ? 404 : 200
            served = list ?? Data("{}".utf8)
        }
        let response = HTTPURLResponse(
            url: url, statusCode: status, httpVersion: "HTTP/1.1",
            headerFields: ["Content-Type": "application/json"]
        )
        if let response {
            client?.urlProtocol(
                self, didReceive: response, cacheStoragePolicy: .notAllowed
            )
        }
        client?.urlProtocol(self, didLoad: served ?? Self.success(for: url, echoing: sentBody))
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}

    /// The API's answer to a review it took: a review submitted comes
    /// back with its id (4242), its station, stars and words, and dates.
    private static func success(for url: URL, echoing body: [String: Any]) -> Data {
        // `URL.path` drops the trailing slash.
        if url.absoluteString.hasSuffix("/delete/") {
            return Data("""
            {"data":{"delete_review":{"__typename":"DeleteReviewResponse","success":true}}}
            """.utf8)
        }
        let review: [String: Any] = [
            "id": 4242,
            "station_id": body["station_id"] ?? NSNull(),
            "song_id": body["song_id"] ?? NSNull(),
            "stars": body["stars"] ?? 0,
            "message": body["message"] ?? "",
            "created_at": "2026-12-11T09:30:00.123456+00:00",
            "updated_at": "2026-12-11T09:30:00.123456+00:00",
            "verified": true,
        ]
        let answer: [String: Any] = ["data": ["submit_review": [
            "__typename": "SubmitReviewResponse",
            "success": true,
            "message": "Review created successfully",
            "created": true,
            "review": review,
        ]]]
        return (try? JSONSerialization.data(withJSONObject: answer)) ?? Data()
    }

    /// URLSession hands a protocol the body as a stream.
    private static func read(_ stream: InputStream) -> Data {
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 4096)
        while stream.hasBytesAvailable {
            let count = stream.read(&buffer, maxLength: buffer.count)
            guard count > 0 else { break }
            data.append(buffer, count: count)
        }
        return data
    }
}

/// Failures a review service reported, for a test to read.
final class ReportedFailures {
    struct Failure {
        let error: Error
        let context: String
        let extra: [String: Any]
    }

    private let lock = NSLock()
    private var failures: [Failure] = []

    var all: [Failure] { lock.withLock { failures } }

    func record(_ error: Error, _ context: String, _ extra: [String: Any]) {
        lock.withLock {
            failures.append(Failure(error: error, context: context, extra: extra))
        }
    }
}
