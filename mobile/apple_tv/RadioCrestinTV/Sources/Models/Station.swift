import Foundation

/// Pared-down model — only the fields the tvOS UI actually consumes.
/// Mirrors the shape returned by `GET /api/v1/stations` so the same
/// REST responses parse without server-side changes. Extra keys present
/// on the wire (description, posts, facebook_page_id, …) are ignored.
struct Station: Codable, Identifiable, Hashable {
    let id: Int
    let slug: String
    let title: String
    let order: Int
    let thumbnailUrl: String?
    var totalListeners: Int?

    let stationStreams: [StationStream]
    var uptime: Uptime?
    var nowPlaying: NowPlaying?
    var reviewsStats: ReviewsStats?

    /// The platforms the station may show on ("web", "ios", "apple_tv"…),
    /// as it allowed (App Store guideline 5.2.3). Nil before the API sent
    /// it: the station then shows, as it always did.
    var platforms: [String]? = nil

    /// Backend-provided station kind. Optional so older API responses that
    /// predate the field still decode — a missing/null value means radio.
    let stationType: String?

    /// Ordered, enabled playlist entries for `station_type == "playlist"`.
    /// Optional and defensively decoded — radio/TV stations omit it.
    /// Replaced by the live playlist sync (`AppState.playlistFetched`).
    var playlistItems: [PlaylistItem]?

    /// DVR (timeshift) variant of the live HLS stream — a 1-hour sliding
    /// window that carries the same `EXT-X-PROGRAM-DATE-TIME` + `DATERANGE`
    /// tags as the short-window live index. Nullable and often absent
    /// (absent entirely in production today).
    ///
    /// Decoded only to future-proof the model against the backend contract;
    /// **DVR/timeshift playback is intentionally NOT implemented on tvOS
    /// yet**, so nothing currently reads this field. Kept so a later feature
    /// can wire up live rewind without another model migration.
    let hlsDvrStreamUrl: String?

    /// The station's loudness gain in dB (`audio_gain_db`, to about -16
    /// LUFS), which the app applies to the streams that do not carry it
    /// already (`StationGain`). Nil before the API sent it.
    var audioGainDb: Double? = nil

    /// How often a playlist station's items are fetched again while it
    /// plays or its page is open (`playlist_refresh_seconds`, set in the
    /// admin). Nil: only while its page is open, every 5 s, as before the
    /// field existed (`PlaylistRefresh`).
    var playlistRefreshSeconds: Int? = nil

    enum CodingKeys: String, CodingKey {
        case id, slug, title, order, platforms
        case thumbnailUrl = "thumbnail_url"
        case totalListeners = "total_listeners"
        case stationStreams = "station_streams"
        case uptime
        case nowPlaying = "now_playing"
        case reviewsStats = "reviews_stats"
        case stationType = "station_type"
        case playlistItems = "playlist_items"
        case hlsDvrStreamUrl = "hls_dvr_stream_url"
        case audioGainDb = "audio_gain_db"
        case playlistRefreshSeconds = "playlist_refresh_seconds"
    }

    /// Whether the station is currently reachable. A **missing** `uptime`
    /// record — the backend omits it when `check_uptime == false` (private
    /// dev/test stations, and some real TV/playlist stations) — means
    /// *unknown*, not down: it reads as `true` so the station stays playable
    /// and shows no warning. Only an explicit `is_up == false` marks a
    /// station as unavailable.
    var isUp: Bool { uptime?.isUp ?? true }

    /// Whether the Apple TV app may show the station: its `platforms`
    /// list `apple_tv`, or the API sent none.
    var showsOnAppleTV: Bool { platforms?.contains("apple_tv") ?? true }

    /// How this station should be played. Parsed case-insensitively;
    /// anything unrecognized (or absent) falls back to `.radio`.
    var kind: StationKind { StationKind(rawWireValue: stationType) }

    /// Playlist entries the tvOS player can actually render, in **wire
    /// order** — the backend serves them newest-first, and the first
    /// array element must play first / show at the top, so we filter
    /// only and never re-sort. Allowlist-based: only `audio` and `video`
    /// survive — YouTube entries (single clips or whole playlists) and
    /// any unknown future type strings cannot be embedded on tvOS and
    /// would only hand AVPlayer an unplayable URL.
    var playableItems: [PlaylistItem] {
        (playlistItems ?? []).filter(\.isPlayable)
    }

    /// True when this is a playlist station whose entries exist but none
    /// is playable on tvOS (YouTube-only lists, unknown types). The UI
    /// shows a friendly explanation instead of a dead player.
    var hasOnlyUnplayableItems: Bool {
        guard kind == .playlist else { return false }
        let items = playlistItems ?? []
        return !items.isEmpty && !items.contains(where: \.isPlayable)
    }

    /// Value reported to analytics for the station kind ("radio"/"tv"/
    /// "playlist"). Never nil so dashboards can group cleanly.
    var kindAnalyticsValue: String { kind.rawValue }

    /// Streams in API order (the audio handler tries them sequentially on
    /// playback failure — the same fallback contract Android implements).
    var orderedStreams: [StationStream] {
        stationStreams.sorted { $0.order < $1.order }
    }

    /// True when the primary (lowest-order) stream is HLS. Used by the
    /// metadata sync to decide whether an offset timestamp is needed.
    var primaryStreamIsHls: Bool {
        orderedStreams.first?.type == "HLS"
    }

    /// The station without its current song, for a copy saved across
    /// launches: the song was current when the copy was made, and an old
    /// session's song must never show as playing now. The next refresh
    /// brings the song back.
    var withoutSong: Station {
        var copy = self
        copy.nowPlaying = nil
        return copy
    }

    /// The station as the screens show it while the API is under
    /// maintenance (`MaintenanceNotice`): without what only the API keeps
    /// current, its song, its uptime, its listeners and its reviews. Its
    /// name, logo, streams and playlist, from the catalog saved last, stay.
    var withoutLiveData: Station {
        var copy = withoutSong
        copy.uptime = nil
        copy.totalListeners = nil
        copy.reviewsStats = nil
        return copy
    }

    /// The streams the player walks, in API order. While the origin's HLS
    /// is skipped (`skippingHls`: the API is under maintenance, and the
    /// HLS hosts answer every playlist with 404) the station starts on its
    /// other streams at once; a station with HLS alone keeps it, the only
    /// way it can play once the maintenance ends.
    func liveStreams(skippingHls: Bool) -> [StationStream] {
        let streams = orderedStreams
        guard skippingHls else { return streams }
        let others = streams.filter { !$0.isHls }
        return others.isEmpty ? streams : others
    }

    /// The station without a song that started longer ago than any song
    /// runs (`SongTimestamp.longestPlay`). Stations that report no songs
    /// keep one fixed label dated when it was set: RVE Sibiu showed
    /// "Durch die Bibel", 181 days old, as the song playing, picture
    /// included, on its card, in Now Playing and in the system's.
    var withoutStaleSong: Station {
        guard let start = nowPlaying?.timestamp.flatMap(SongTimestamp.date(from:)),
              SongTimestamp.songStart(start, seenAt: Date()) == nil
        else { return self }
        return withoutSong
    }

    var songTitle: String { nowPlaying?.song?.name ?? "" }
    var songArtist: String { nowPlaying?.song?.artist?.name ?? "" }
    /// The id of the shown song, 0 when unknown.
    var songId: Int { nowPlaying?.song?.id ?? 0 }
    /// Whether the shown song (on the audio's clock, the one heard) has
    /// lyrics to open.
    var songHasLyrics: Bool { nowPlaying?.song?.hasLyrics ?? false }
    var songCategories: [String] { nowPlaying?.song?.categories ?? [] }
    var songYoutubeUrl: String? { nowPlaying?.song?.youtubeUrl }
    var songThumbnailUrl: String? {
        nowPlaying?.song?.thumbnailUrl ?? nowPlaying?.song?.artist?.thumbnailUrl
    }

    /// Secondary line shown under the station title on its card. Radio
    /// stations surface the current song, and without one their own name
    /// again, as the player does: every card says the same two things.
    /// Playlist and TV stations never carry a `now_playing` song, so
    /// rather than render an empty line they get a typed descriptor: a
    /// playlist summary (playable-item count, or a plain label when there's
    /// nothing to count) or a live-TV label.
    /// A playlist of YouTube clips, on its band: "25 de clipuri · se deschid
    /// în YouTube".
    var youTubeClipsLine: String {
        let count = (playlistItems ?? []).filter(\.isYouTube).count
        return RomanianCount.phrase(count, one: "clip", many: "clipuri") + " · se deschid în YouTube"
    }

    var cardSubtitle: String {
        switch kind {
        case .radio:
            return songTitle.isEmpty ? title : songTitle
        case .tv:
            return "Transmisie în direct"
        case .playlist:
            let itemCount = playableItems.count
            guard itemCount > 0 else { return "Playlist" }
            let count = RomanianCount.phrase(itemCount, one: "clip", many: "clipuri")
            return "Playlist · \(count)"
        }
    }

    /// URL list to try in order: song / artist art first (so the user
    /// sees the actual album cover when available), then station logo.
    /// Mirrors Station.displayThumbnail in the Flutter app.
    var displayThumbnailURLs: [URL] {
        [songThumbnailUrl, thumbnailUrl]
            .compactMap { $0 }
            .compactMap { URL(string: $0) }
    }

    /// Server-computed average rating (0..5). 0 when no reviews.
    var averageRating: Double {
        reviewsStats?.averageRating ?? 0
    }

    var reviewCount: Int {
        reviewsStats?.numberOfReviews ?? 0
    }

    /// Review-based score used by the recommended sort: average × count.
    /// Stations with many high reviews float to the top.
    var reviewScore: Double {
        averageRating * Double(reviewCount)
    }

    /// Returns a copy with `now_playing`, `uptime`, and listener count
    /// replaced from the `/stations-metadata` payload. Mirrors the Flutter
    /// `_mergeStationWithMetadata` logic — `liveListeners` (when supplied)
    /// always wins over the offset metadata's listener count so the
    /// audience number reflects what's actually listening *now* rather
    /// than what was listening at the HLS playback timestamp.
    func merging(_ metadata: StationMetadata, liveListeners: Int?) -> Station {
        var copy = self
        if let m = metadata.uptime {
            copy.uptime = m
        }
        if let np = metadata.now_playing {
            copy.nowPlaying = NowPlaying(
                id: nowPlaying?.id ?? 0,
                timestamp: np.timestamp,
                song: np.song,
                recordingStartedAt: np.recording_started_at,
                recordingRate: np.recording_rate
            )
            copy.totalListeners = liveListeners ?? np.listeners ?? totalListeners
        }
        return copy
    }
}

/// The three playback experiences a station can offer.
enum StationKind: String, Hashable {
    case radio
    case tv
    case playlist

    /// Maps the raw `station_type` wire string (any casing) to a kind.
    /// Unknown / missing / null all collapse to `.radio`.
    init(rawWireValue: String?) {
        switch rawWireValue?.lowercased() {
        case "tv": self = .tv
        case "playlist": self = .playlist
        default: self = .radio
        }
    }
}

/// One entry in a playlist station. The wire delivers entries
/// newest-first (descending `playlist_item_order`) and enabled-only;
/// apps must preserve that order exactly, so nothing re-sorts by
/// `order`. `type` is `audio`, `video`, `youtube`, or
/// `youtube_playlist` (the YouTube kinds — and any future type
/// strings — are unplayable on tvOS).
struct PlaylistItem: Codable, Hashable, Identifiable {
    let id: Int
    let order: Int
    let type: String
    let url: String
    let title: String
    let thumbnailUrl: String?
    let durationSeconds: Int?

    enum CodingKeys: String, CodingKey {
        case id, order, type, url, title
        case thumbnailUrl = "thumbnail_url"
        case durationSeconds = "duration_seconds"
    }

    var isVideo: Bool { type.lowercased() == "video" }
    var isAudio: Bool { type.lowercased() == "audio" }

    /// True when tvOS can render this item natively. Allowlist — only
    /// `audio` and `video` qualify, so `youtube`, `youtube_playlist`,
    /// and any unknown future type degrade to "not playable" instead of
    /// handing AVPlayer a URL it cannot open.
    var isPlayable: Bool { isAudio || isVideo }
}

struct ReviewsStats: Codable, Hashable {
    let averageRating: Double
    let numberOfReviews: Int

    enum CodingKeys: String, CodingKey {
        case averageRating = "average_rating"
        case numberOfReviews = "number_of_reviews"
    }
}

struct StationStream: Codable, Hashable {
    let order: Int
    let type: String
    let streamUrl: String

    enum CodingKeys: String, CodingKey {
        case order, type
        case streamUrl = "stream_url"
    }

    var isHls: Bool { type == "HLS" }
}

struct Uptime: Codable, Hashable {
    let isUp: Bool
    let timestamp: String?

    enum CodingKeys: String, CodingKey {
        case isUp = "is_up"
        case timestamp
    }
}

struct NowPlaying: Codable, Hashable {
    let id: Int
    let timestamp: String?
    let song: Song?
    /// When the song's recording, as the lyrics worker found it on YouTube,
    /// started on the station's audio: measured by matching the station's
    /// sound to the recording, a little after the song starts. Synced
    /// lyrics timed on that recording count from it (`LyricsTiming`).
    var recordingStartedAt: String?
    /// Seconds of that recording the station plays each second (1.008 when
    /// our copy runs 0.8% slow), measured a little later; nil means 1.
    var recordingRate: Double?

    enum CodingKeys: String, CodingKey {
        case id, timestamp, song
        case recordingStartedAt = "recording_started_at"
        case recordingRate = "recording_rate"
    }
}

struct Song: Codable, Hashable {
    let id: Int
    let name: String
    let thumbnailUrl: String?
    let artist: Artist?
    /// Whether the API has words for it (`/songs/<id>/lyrics/`), which
    /// the player's lyrics button opens. Absent before the API sent it.
    var hasLyrics: Bool = false
    /// Its moods' slugs ("craciun", "linistit"): the background pictures
    /// sharing one show more often while it is heard. Empty before the
    /// API sent them.
    var categories: [String] = []
    /// Its own video on YouTube (`https://www.youtube.com/watch?v=<id>`),
    /// which "Melodii recente" opens instead of a search for it
    /// (`YouTubeLink.song(title:artist:youtubeUrl:)`). Nil for most songs,
    /// and before the API sent it.
    var youtubeUrl: String? = nil

    enum CodingKeys: String, CodingKey {
        case id, name, artist, categories
        case thumbnailUrl = "thumbnail_url"
        case hasLyrics = "has_lyrics"
        case youtubeUrl = "youtube_url"
    }
}

extension Song {
    /// Decodes the song with its name as the listener reads it
    /// (`displayName(of:)`), wherever it comes from: the catalog, the
    /// metadata, the history, so they keep naming the same song.
    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.init(
            id: try container.decode(Int.self, forKey: .id),
            name: Self.displayName(
                of: try container.decode(String.self, forKey: .name)
            ),
            thumbnailUrl: try container.decodeIfPresent(
                String.self, forKey: .thumbnailUrl
            ),
            artist: try container.decodeIfPresent(Artist.self, forKey: .artist),
            hasLyrics: try container.decodeIfPresent(
                Bool.self, forKey: .hasLyrics
            ) ?? false,
            categories: try container.decodeIfPresent(
                [String].self, forKey: .categories
            ) ?? [],
            youtubeUrl: try container.decodeIfPresent(
                String.self, forKey: .youtubeUrl
            )
        )
    }

    /// `name` without what some stations' metadata leaves on it, shown on
    /// the card, in Now Playing and in the system's: an audio file
    /// extension (Calea Spre Cer Popular: "Lasa-L sa te-atinga.mp3"), a
    /// lone % or # after the last word (Old Christian Radio: "My Very Best
    /// Friend %"), and spaces around it. A % after a number, as in
    /// "100 %", stays.
    ///
    /// Taken off until none is left, so a name read again, from the saved
    /// catalog, comes out the same and keeps naming the same song.
    static func displayName(of name: String) -> String {
        var shown = name
        while true {
            let trimmed = shown.trimmingCharacters(in: .whitespacesAndNewlines)
            let cleaned = withoutAudioExtension(withoutMarker(trimmed))
            if cleaned == shown { return shown }
            shown = cleaned
        }
    }

    private static func withoutAudioExtension(_ name: String) -> String {
        guard let dot = name.lastIndex(of: "."), dot > name.startIndex,
              audioExtensions.contains(
                  name[name.index(after: dot)...].lowercased()
              )
        else { return name }
        return String(name[..<dot])
    }

    private static func withoutMarker(_ name: String) -> String {
        guard let marker = name.last, marker == "%" || marker == "#" else {
            return name
        }
        let words = name.dropLast()
        guard words.last?.isWhitespace == true,
              let lastWord = words.split(whereSeparator: \.isWhitespace).last
        else { return name }
        // A percentage, as in "100 %"; "mp3 %" is no number.
        let isNumber = lastWord.contains(where: \.isNumber)
            && lastWord.allSatisfy { $0.isNumber || $0 == "." || $0 == "," }
        guard marker == "#" || !isNumber else { return name }
        return String(words)
    }

    private static let audioExtensions: Set<String> = [
        "mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "wma",
    ]
}

struct Artist: Codable, Hashable {
    let id: Int
    let name: String
    let thumbnailUrl: String?

    enum CodingKeys: String, CodingKey {
        case id, name
        case thumbnailUrl = "thumbnail_url"
    }
}
