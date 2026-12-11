import Foundation

/// Why the listener says a song's lyrics are wrong, as the API names it
/// (`LyricsReportReason` in the backend), in the order the sheet lists it.
enum LyricsReportReason: String, CaseIterable, Identifiable {
    case otherSong = "other_song"
    case outOfSync = "out_of_sync"
    case typos
    case other

    var id: String { rawValue }

    /// The row the listener picks with the remote: no typing on a TV.
    var title: String {
        switch self {
        case .otherSong: "Sunt versurile altei melodii"
        case .outOfSync: "Nu se potrivesc cu momentul cântat"
        case .typos: "Au greșeli în text"
        case .other: "Altceva"
        }
    }
}

/// The song a report is about, taken when the sheet opens: the next song
/// may start while the listener picks a reason, and the report stays about
/// the one heard (as `StationShareSheet` keeps its link).
struct LyricsReportSong: Identifiable, Equatable {
    let songId: Int
    let stationId: Int
    let title: String
    let artist: String

    var id: Int { songId }

    init(songId: Int, stationId: Int, title: String, artist: String) {
        self.songId = songId
        self.stationId = stationId
        self.title = title
        self.artist = artist
    }

    init(station: Station) {
        self.init(songId: station.songId, stationId: station.id,
                  title: station.songTitle, artist: station.songArtist)
    }
}

/// Why the API did not take a report; the sheet only says it failed.
enum LyricsReportError: Error, LocalizedError {
    case http(Int)
    case unreadableAnswer

    var errorDescription: String? {
        switch self {
        case .http(let code): return "HTTP \(code) from the lyrics report API"
        case .unreadableAnswer: return "Unreadable answer from the lyrics report API"
        }
    }
}

/// Tells the API that a song's lyrics are wrong: a JSON POST to
/// `/songs/<id>/lyrics/report/` with the reason, the station, the device
/// and the app's version. The API keeps one report per device and song: a
/// second one replaces the first.
struct LyricsReportService {
    /// Takes a failure, where it happened and the song and station.
    typealias FailureReporter =
        (Error, _ context: String, _ extra: [String: Any]) -> Void

    private let session: URLSession
    private let baseURL: String
    private let deviceId: () -> String
    private let appVersion: String
    private let reportFailure: FailureReporter

    init(
        session: URLSession = .shared,
        baseURL: String = LyricsReportService.base,
        deviceId: @escaping () -> String = { DeviceIdentity.deviceId },
        appVersion: String = Bundle.main.infoDictionary?["CFBundleShortVersionString"]
            as? String ?? "",
        reportFailure: @escaping FailureReporter = {
            Analytics.captureError($0, context: $1, extra: $2)
        }
    ) {
        self.session = session
        self.baseURL = baseURL
        self.deviceId = deviceId
        self.appVersion = appVersion
        self.reportFailure = reportFailure
    }

    /// The API's, or in a debug build the one `-reportsAPI` names.
    static var base: String {
        #if DEBUG
        if let base = DebugLaunch.reportsAPI { return base }
        #endif
        return API.base
    }

    /// Sends the report; false when it did not reach the API, the failure
    /// reported (analytics by default) for the sheet to offer a retry.
    func send(_ reason: LyricsReportReason, about song: LyricsReportSong) async -> Bool {
        do {
            try await post(reason, about: song)
            return true
        } catch {
            reportFailure(error, "lyrics_report", [
                "song_id": song.songId, "station_id": song.stationId,
                "reason": reason.rawValue,
            ])
            return false
        }
    }

    private func post(_ reason: LyricsReportReason, about song: LyricsReportSong) async throws {
        guard let url = URL(string: "\(baseURL)/songs/\(song.songId)/lyrics/report/") else {
            throw APIError.invalidURL
        }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = 15
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.httpBody = try JSONSerialization.data(
            withJSONObject: body(reason, about: song), options: [.sortedKeys]
        )
        let (_, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw LyricsReportError.unreadableAnswer
        }
        // 201 for a new report, 200 for one that replaced the device's.
        guard (200..<300).contains(http.statusCode) else {
            throw LyricsReportError.http(http.statusCode)
        }
    }

    /// The JSON body: the station only when it has an id.
    func body(_ reason: LyricsReportReason, about song: LyricsReportSong) -> [String: Any] {
        var body: [String: Any] = [
            "reason": reason.rawValue,
            "device_id": deviceId(),
            "platform": "apple_tv",
            "app_version": appVersion,
        ]
        if song.stationId > 0 { body["station_id"] = song.stationId }
        return body
    }
}
