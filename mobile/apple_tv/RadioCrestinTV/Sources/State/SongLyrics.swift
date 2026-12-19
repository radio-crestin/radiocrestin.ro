import Foundation

/// A song's lyrics from the API (`/api/v1/songs/<id>/lyrics/`): the words
/// to read, and when the song has them, its lines with the moment each is
/// sung, which the backend parses from LRC.
struct SongLyrics: Decodable, Equatable {
    let lyrics: String?
    let synced: [LyricLine]?
    /// Whether the lines' times count from the start of the recording the
    /// lyrics worker found (then `NowPlaying.recordingStartedAt` says when
    /// it started on the station), not from an unknown version's start.
    var syncedToRecording: Bool?

    enum CodingKeys: String, CodingKey {
        case lyrics, synced
        case syncedToRecording = "synced_to_recording"
    }

    /// Its verses for reading: blocks of lines, split at blank lines.
    var verses: [String] {
        SongLyrics.verses(of: lyrics ?? "")
    }

    var isEmpty: Bool {
        (lyrics ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && (synced ?? []).isEmpty
    }

    static func verses(of text: String) -> [String] {
        text.replacingOccurrences(of: "\r\n", with: "\n")
            .components(separatedBy: "\n\n")
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
    }
}

/// One line of synced lyrics; an empty one is a pause in the singing.
struct LyricLine: Decodable, Equatable {
    /// Seconds from the start of the song.
    let time: TimeInterval
    let text: String
}

/// Which line of synced lyrics is being sung.
enum LyricsTiming {
    /// The line sung `elapsed` seconds into the song: the last one started
    /// by then. Nil before the first line, during the introduction.
    static func currentLine(at elapsed: TimeInterval, in lines: [LyricLine]) -> Int? {
        lines.lastIndex { $0.time <= elapsed }
    }

    /// When the next line starts after `elapsed`, nil after the last one.
    static func nextChange(after elapsed: TimeInterval, in lines: [LyricLine]) -> TimeInterval? {
        lines.first { $0.time > elapsed }?.time
    }

    /// When the lines' times count from on the broadcast timeline: the
    /// recording's start where the lines were timed on it and the station's
    /// audio was matched to it, else the song's start in the metadata,
    /// which can be seconds off (a crossfade, a late title).
    static func songStart(of lyrics: SongLyrics, on station: Station) -> Date? {
        if lyrics.syncedToRecording == true, let recordingStart = station.recordingStartDate {
            return recordingStart
        }
        return station.songStartDate
    }

    /// Seconds of the lines' timeline each second of the station: the
    /// rate the station plays the recording at, when the lines count from
    /// its start (`songStart(of:on:)`), else 1.
    static func rate(of lyrics: SongLyrics, on station: Station) -> Double {
        lyrics.syncedToRecording == true && station.recordingStartDate != nil ? station.recordingRate : 1
    }

    /// How far into its song the listener is: from the song's start on the
    /// broadcast timeline to the moment the listener hears (`HeardClock`),
    /// so the lines follow the audio whatever its buffer. Nil when the
    /// start is unknown.
    static func elapsed(
        songStart: Date?,
        heardClock: HeardClock,
        at now: Date,
        rate: Double = 1
    ) -> TimeInterval? {
        songStart.map { heardClock.heardNow(at: now).timeIntervalSince($0) * rate }
    }
}

/// Loads lyrics by song id and keeps them for the session: the player
/// fetches a song's lyrics as soon as it shows a song that has them, so the
/// playing screen shows them at once.
@MainActor
final class SongLyricsStore: ObservableObject {
    enum Entry: Equatable {
        case loading
        case loaded(SongLyrics)
        case failed
    }

    /// The app's one store: the lyrics button and the resting screen
    /// (`AmbientLyrics`) fetch a song's lyrics once between them.
    static let shared = SongLyricsStore()

    @Published private(set) var entries: [Int: Entry] = [:]

    private let fetch: (Int) async throws -> SongLyrics

    init(fetch: @escaping (Int) async throws -> SongLyrics = SongLyricsStore.fetchFromAPI) {
        self.fetch = fetch
    }

    /// Fetches the song's lyrics unless they are loaded or loading; a
    /// failed fetch is tried again.
    func load(songId: Int) async {
        guard songId > 0 else { return }
        switch entries[songId] {
        case .loading, .loaded: return
        case .failed, nil: break
        }
        entries[songId] = .loading
        do {
            entries[songId] = .loaded(try await fetch(songId))
        } catch {
            entries[songId] = .failed
        }
    }

    nonisolated static func fetchFromAPI(songId: Int) async throws -> SongLyrics {
        #if DEBUG
        if let fixture = LyricsFixture.lyrics { return fixture }
        #endif
        guard let url = URL(string: "\(API.base)/songs/\(songId)/lyrics/") else {
            throw APIError.invalidURL
        }
        return try await RestClient().get(url, as: SongLyrics.self)
    }
}
