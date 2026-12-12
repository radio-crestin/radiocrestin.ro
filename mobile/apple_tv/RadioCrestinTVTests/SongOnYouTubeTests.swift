import XCTest
@testable import RadioCrestinTV

/// A song of "Melodii recente" on YouTube: its QR code opens the song's
/// own video when the API has one (`youtube_url`), and the search for it
/// otherwise, as before the API sent the key.
@MainActor
final class SongOnYouTubeTests: XCTestCase {

    private let video = "https://www.youtube.com/watch?v=X3RvK_bJris"
    private let search =
        "https://www.youtube.com/results?search_query=Har%20Eldad"

    private func link(_ youtubeUrl: String?) -> String? {
        YouTubeLink.song(title: "Har", artist: "Eldad", youtubeUrl: youtubeUrl)?
            .absoluteString
    }

    private func decodeSong(_ json: String) throws -> Song {
        try JSONDecoder().decode(Song.self, from: Data(json.utf8))
    }

    // MARK: - The link

    func test_a_song_with_its_own_video_opens_the_video() {
        XCTAssertEqual(link(video), video)
        XCTAssertTrue(
            SongEntry(title: "Har", artist: "Eldad", timestamp: Date(),
                      youtubeUrl: video).hasYouTubeVideo
        )
    }

    func test_a_song_with_its_own_video_opens_in_the_youtube_app_too() {
        XCTAssertEqual(
            YouTubeLink.appURLs(forSong: "https://youtu.be/X3RvK_bJris?si=abc")
                .map(\.absoluteString),
            [
                "youtube://www.youtube.com/watch?v=X3RvK_bJris",
                "youtube://watch/X3RvK_bJris",
            ]
        )
    }

    func test_a_song_without_its_own_video_has_no_youtube_app_link() {
        // The app lands on its home for a search: only the phone gets one.
        for youtubeUrl in [nil, "", "http://www.youtube.com/watch?v=X3RvK_bJris",
                           "https://www.youtube.com/watch?v=X3RvK"] {
            XCTAssertTrue(YouTubeLink.appURLs(forSong: youtubeUrl).isEmpty,
                          youtubeUrl ?? "nil")
        }
    }

    func test_the_video_link_is_the_plain_watch_link() {
        let links = [
            "https://youtube.com/watch?v=X3RvK_bJris&t=30s",
            "https://m.youtube.com/watch?feature=share&v=X3RvK_bJris",
            "https://youtu.be/X3RvK_bJris?si=abc",
        ]
        for youtubeUrl in links {
            XCTAssertEqual(link(youtubeUrl), video, youtubeUrl)
        }
    }

    func test_a_song_without_a_usable_video_opens_the_search() {
        let links: [String?] = [
            nil,
            "",
            "https://vimeo.com/watch?v=X3RvK_bJris",
            "https://example.com/X3RvK_bJris",
            "http://www.youtube.com/watch?v=X3RvK_bJris",
            "https://www.youtube.com/watch?v=bad/id",
            "https://www.youtube.com/watch?v=X3RvK",
            "https://www.youtube.com/watch?v=X3RvK_bJris1",
            "https://www.youtube.com/watch",
            "https://www.youtube.com/playlist?list=PLC77007E23FF423C6",
            "not a link",
        ]
        for youtubeUrl in links {
            XCTAssertEqual(link(youtubeUrl), search, youtubeUrl ?? "nil")
            XCTAssertFalse(
                SongEntry(title: "Har", artist: "Eldad", timestamp: Date(),
                          youtubeUrl: youtubeUrl).hasYouTubeVideo,
                youtubeUrl ?? "nil"
            )
        }
    }

    func test_a_row_opens_the_link_of_its_song() {
        let withVideo = SongEntry(title: "Har", artist: "Eldad",
                                  timestamp: Date(), youtubeUrl: video)
        let withoutVideo = SongEntry(title: "Har", artist: "Eldad",
                                     timestamp: Date())

        XCTAssertEqual(withVideo.youTubeLink?.absoluteString, video)
        XCTAssertEqual(withoutVideo.youTubeLink?.absoluteString, search)
    }

    // MARK: - Decoding

    func test_a_song_decodes_its_video() throws {
        let song = try decodeSong("""
            {"id": 1, "name": "Har", "youtube_url": "\(video)"}
            """)
        XCTAssertEqual(song.youtubeUrl, video)
    }

    func test_a_song_without_the_key_or_with_null_has_no_video() throws {
        XCTAssertNil(try decodeSong(#"{"id": 1, "name": "Har"}"#).youtubeUrl)
        XCTAssertNil(
            try decodeSong(#"{"id": 1, "name": "Har", "youtube_url": null}"#)
                .youtubeUrl
        )
    }

    /// The private stations are saved with their songs (`tv.privateStations`);
    /// the ones an older version saved have no `youtube_url`.
    func test_stations_saved_before_the_key_still_decode() throws {
        let saved = """
            [{"id": 100, "slug": "privat", "title": "Privat", "order": 0,
              "station_streams": [],
              "now_playing": {"id": 3, "timestamp": "2026-12-08T10:00:00Z",
                "song": {"id": 5, "name": "Har", "thumbnail_url": null,
                         "has_lyrics": true, "categories": ["linistit"]}}}]
            """
        let stations = try JSONDecoder().decode([Station].self, from: Data(saved.utf8))

        XCTAssertEqual(stations.first?.songTitle, "Har")
        XCTAssertEqual(stations.first?.songHasLyrics, true)
        XCTAssertNil(stations.first?.songYoutubeUrl)
    }

    func test_a_saved_song_keeps_its_video() throws {
        let song = Song(id: 5, name: "Har", thumbnailUrl: nil, artist: nil,
                        youtubeUrl: video)

        let read = try JSONDecoder().decode(
            Song.self, from: JSONEncoder().encode(song)
        )

        XCTAssertEqual(read, song)
    }

    /// `/stations-metadata` and `/stations-metadata-history` carry the
    /// song as `/stations` does.
    func test_the_metadata_and_its_history_carry_the_video() throws {
        let metadata = try JSONDecoder().decode(StationMetadata.self, from: Data("""
            {"id": 1, "now_playing": {"timestamp": null,
              "song": {"id": 5, "name": "Har", "youtube_url": "\(video)"}}}
            """.utf8))
        XCTAssertEqual(metadata.now_playing?.song?.youtubeUrl, video)

        let entries = try JSONDecoder().decode([SongHistoryItem].self, from: Data("""
            [{"timestamp": "2026-12-08T10:00:00Z",
              "song": {"id": 5, "name": "Har", "youtube_url": "\(video)"}},
             {"timestamp": "2026-12-08T09:56:00Z",
              "song": {"id": 6, "name": "Pace"}}]
            """.utf8))
        XCTAssertEqual(entries.map(\.song?.youtubeUrl), [video, nil])
    }

    // MARK: - "Melodii recente"

    func test_the_history_of_the_api_lists_each_song_with_its_video() async throws {
        let suite = "SongOnYouTubeTests.\(UUID().uuidString)"
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
        }
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: UserDefaults(suiteName: suite) ?? .standard,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
        let formatter = ISO8601DateFormatter()
        try StubAPIProtocol.serveHistory([
            ["timestamp": formatter.string(from: Date().addingTimeInterval(-900)),
             "song": ["id": 6, "name": "Pace"]],
            ["timestamp": formatter.string(from: Date().addingTimeInterval(-600)),
             "song": ["id": 5, "name": "Har", "youtube_url": video]],
        ])

        await appState.loadSongHistoryIfNeeded(for: "s")

        let entries = appState.songHistory.entries(for: "s")
        XCTAssertEqual(entries.map(\.title), ["Har", "Pace"])
        XCTAssertEqual(entries.map(\.youtubeUrl), [video, nil])
    }

    func test_one_play_keeps_the_video_whichever_source_brought_it() {
        let start = Date(timeIntervalSince1970: 1_793_395_600)
        let seeded = SongHistoryStore()
        seeded.record(songTitle: "Har", artist: "Eldad", startedAt: start, for: "s")
        seeded.seed([
            SongEntry(title: "Har", artist: "Eldad", timestamp: start,
                      youtubeUrl: video),
        ], for: "s")

        let recorded = SongHistoryStore()
        recorded.seed([
            SongEntry(title: "Har", artist: "Eldad", timestamp: start),
        ], for: "s")
        recorded.record(songTitle: "Har", artist: "Eldad", startedAt: start,
                        youtubeUrl: video, for: "s")

        XCTAssertEqual(seeded.entries(for: "s").map(\.youtubeUrl), [video])
        XCTAssertEqual(recorded.entries(for: "s").map(\.youtubeUrl), [video])
    }
}
