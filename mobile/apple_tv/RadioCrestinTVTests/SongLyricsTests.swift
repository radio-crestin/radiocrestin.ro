import XCTest
@testable import RadioCrestinTV

/// Song lyrics: what the API sends, which line is sung where the listener
/// is in the song, and the flag that shows the player's lyrics button.
final class SongLyricsTests: XCTestCase {
    private let lines = [
        LyricLine(time: 12.5, text: "Domnul este Păstorul meu:"),
        LyricLine(time: 17, text: "nu voi duce lipsă de nimic."),
        LyricLine(time: 21, text: ""),
        LyricLine(time: 25, text: "El mă paște în pășuni verzi"),
    ]

    private func decode<T: Decodable>(_ json: String, as type: T.Type) throws -> T {
        try JSONDecoder().decode(type, from: Data(json.utf8))
    }

    // MARK: - The API's answer

    func test_synced_lyrics_decode_with_their_times() throws {
        let lyrics = try decode("""
        {"id": 7, "lyrics": "Domnul este Păstorul meu:\\n\\nAleluia",
         "synced": [{"time": 12.5, "text": "Domnul este Păstorul meu:"}, {"time": 20, "text": ""}],
         "source": "lrclib"}
        """, as: SongLyrics.self)

        XCTAssertEqual(lyrics.synced, [
            LyricLine(time: 12.5, text: "Domnul este Păstorul meu:"),
            LyricLine(time: 20, text: ""),
        ])
        XCTAssertEqual(lyrics.verses, ["Domnul este Păstorul meu:", "Aleluia"])
        XCTAssertFalse(lyrics.isEmpty)
    }

    func test_a_song_without_lyrics_decodes_empty() throws {
        let lyrics = try decode(
            #"{"id": 7, "lyrics": null, "synced": null, "source": null}"#,
            as: SongLyrics.self
        )
        XCTAssertTrue(lyrics.isEmpty)
        XCTAssertEqual(lyrics.verses, [])
    }

    func test_verses_split_at_blank_lines_and_drop_stray_space() {
        XCTAssertEqual(
            SongLyrics.verses(of: "Unu\r\nDoi\r\n\r\n  Trei  \n\n\n\nPatru\n"),
            ["Unu\nDoi", "Trei", "Patru"]
        )
    }

    func test_has_lyrics_decodes_and_defaults_to_false_for_older_answers() throws {
        let flagged = try decode(
            #"{"id": 1, "name": "Har", "thumbnail_url": null, "has_lyrics": true}"#,
            as: Song.self
        )
        let older = try decode(
            #"{"id": 1, "name": "Har", "thumbnail_url": null}"#,
            as: Song.self
        )
        XCTAssertTrue(flagged.hasLyrics)
        XCTAssertFalse(older.hasLyrics)
    }

    // MARK: - The line sung

    func test_no_line_is_sung_in_the_introduction() {
        XCTAssertNil(LyricsTiming.currentLine(at: 0, in: lines))
        XCTAssertNil(LyricsTiming.currentLine(at: 12.4, in: lines))
        XCTAssertNil(LyricsTiming.currentLine(at: -30, in: lines), "the song not reached yet")
    }

    func test_a_line_is_sung_from_its_time_until_the_next_one() {
        XCTAssertEqual(LyricsTiming.currentLine(at: 12.5, in: lines), 0)
        XCTAssertEqual(LyricsTiming.currentLine(at: 16.9, in: lines), 0)
        XCTAssertEqual(LyricsTiming.currentLine(at: 17, in: lines), 1)
        XCTAssertEqual(LyricsTiming.currentLine(at: 22, in: lines), 2, "a pause is a line of its own")
    }

    func test_the_last_line_stays_after_its_time() {
        XCTAssertEqual(LyricsTiming.currentLine(at: 600, in: lines), 3)
        XCTAssertNil(LyricsTiming.currentLine(at: 10, in: []))
    }

    func test_the_next_change_is_the_next_lines_time() {
        XCTAssertEqual(LyricsTiming.nextChange(after: 0, in: lines), 12.5)
        XCTAssertEqual(LyricsTiming.nextChange(after: 12.5, in: lines), 17)
        XCTAssertNil(LyricsTiming.nextChange(after: 25, in: lines))
    }

    // MARK: - Where the listener is in the song

    /// 2-minute mode: the audio is two minutes behind live, so the song
    /// that started 130 s ago live is 10 s in for the listener.
    func test_the_song_is_as_far_in_as_the_audio_the_listener_hears() {
        let now = Date(timeIntervalSince1970: 1_793_400_000)
        let start = now.addingTimeInterval(-130)

        let elapsed = LyricsTiming.elapsed(
            songStart: start, heardClock: .behindLive(120), at: now
        )

        XCTAssertEqual(elapsed ?? .nan, 10, accuracy: 0.001)
    }

    func test_paused_the_song_stays_where_it_was_paused() {
        let pausedAt = Date(timeIntervalSince1970: 1_793_400_000)
        let start = pausedAt.addingTimeInterval(-40)

        for later in [0.0, 60, 600] {
            let elapsed = LyricsTiming.elapsed(
                songStart: start,
                heardClock: .stopped(at: pausedAt),
                at: pausedAt.addingTimeInterval(later)
            )
            XCTAssertEqual(elapsed ?? .nan, 40, accuracy: 0.001)
        }
    }

    func test_live_audio_is_as_far_in_as_the_wall_clock() {
        let now = Date(timeIntervalSince1970: 1_793_400_000)
        XCTAssertEqual(
            LyricsTiming.elapsed(songStart: now.addingTimeInterval(-75), heardClock: .behindLive(0), at: now) ?? .nan,
            75, accuracy: 0.001
        )
        XCTAssertNil(LyricsTiming.elapsed(songStart: nil, heardClock: .behindLive(0), at: now))
    }

    // MARK: - Lines timed on the recording

    func test_lines_timed_on_the_recording_say_so() throws {
        let timed = try decode("""
        {"lyrics": "Har", "synced": [{"time": 3, "text": "Har"}], "synced_to_recording": true}
        """, as: SongLyrics.self)
        let older = try decode(#"{"lyrics": "Har", "synced": null}"#, as: SongLyrics.self)

        XCTAssertEqual(timed.syncedToRecording, true)
        XCTAssertNil(older.syncedToRecording)
    }

    /// The station's audio matched the recording 2.3 s after the title
    /// changed: lines timed on that recording count from there.
    func test_lines_timed_on_the_recording_count_from_its_start_on_the_station() throws {
        let songStart = Date().addingTimeInterval(-60)
        let recordingStart = songStart.addingTimeInterval(2.3)
        let measured = playing(songStart: songStart, recordingStart: recordingStart)
        let timed = SongLyrics(lyrics: "Har", synced: lines, syncedToRecording: true)

        XCTAssertEqual(try XCTUnwrap(LyricsTiming.songStart(of: timed, on: measured)).timeIntervalSince(recordingStart),
                       0, accuracy: 0.001)
        // Lines timed on another version, or a recording not matched yet: the title's start.
        for (lyrics, station) in [(SongLyrics(lyrics: "Har", synced: lines), measured),
                                  (timed, playing(songStart: songStart, recordingStart: nil))] {
            XCTAssertEqual(try XCTUnwrap(LyricsTiming.songStart(of: lyrics, on: station)).timeIntervalSince(songStart),
                           0, accuracy: 0.001)
        }
    }

    /// The recording's start is measured after the song starts: the payload
    /// at the audio's moment, fetched before, lacks it; the live one has it.
    func test_a_plays_recording_start_comes_from_the_source_that_has_it() throws {
        let start = "2026-12-08T11:24:51.037560+00:00"
        let song = Song(id: 29217, name: "Mai este har", thumbnailUrl: nil, artist: nil)
        let heardAt = try XCTUnwrap(SongTimestamp.date(from: start)).addingTimeInterval(60)

        let merged = StationMetadataMerge.audibleSong(
            shown: nil,
            catalog: nil,
            live: NowPlayingMetadata(timestamp: start, listeners: 3, song: song,
                                     recording_started_at: "2026-12-08T11:24:53.310+00:00"),
            offset: NowPlayingMetadata(timestamp: start, listeners: 3, song: song),
            heardAt: heardAt
        )

        XCTAssertEqual(merged?.recordingStartedAt, "2026-12-08T11:24:53.310+00:00")
    }

    /// A re-upload of "Păstorul meu" ran 0.8% slower than the station:
    /// lines timed on it run at the measured rate.
    func test_lines_timed_on_a_copy_played_faster_follow_its_rate() throws {
        let now = Date()
        let recordingStart = now.addingTimeInterval(-100)
        let station = playing(songStart: recordingStart, recordingStart: recordingStart, rate: 1.008)
        let timed = SongLyrics(lyrics: "Har", synced: lines, syncedToRecording: true)

        let rate = LyricsTiming.rate(of: timed, on: station)
        XCTAssertEqual(rate, 1.008, accuracy: 0.0001)
        XCTAssertEqual(try XCTUnwrap(LyricsTiming.elapsed(songStart: recordingStart, heardClock: .behindLive(0),
                                                          at: now, rate: rate)), 100.8, accuracy: 0.01)
        XCTAssertEqual(LyricsTiming.rate(of: SongLyrics(lyrics: "Har", synced: lines), on: station), 1)
        XCTAssertEqual(playing(songStart: now, recordingStart: now, rate: 1.4).recordingRate, 1)
    }

    func test_a_plays_rate_comes_with_the_start_from_the_source_that_measured_it() throws {
        let start = "2026-12-08T11:24:51.037560+00:00"
        let song = Song(id: 29217, name: "Mai este har", thumbnailUrl: nil, artist: nil)
        let merged = StationMetadataMerge.audibleSong(
            shown: nil,
            catalog: nil,
            live: NowPlayingMetadata(timestamp: start, listeners: 3, song: song,
                                     recording_started_at: "2026-12-08T11:24:53.101+00:00", recording_rate: 1.008),
            offset: NowPlayingMetadata(timestamp: start, listeners: 3, song: song,
                                       recording_started_at: "2026-12-08T11:24:53.310+00:00"),
            heardAt: try XCTUnwrap(SongTimestamp.date(from: start)).addingTimeInterval(160)
        )

        XCTAssertEqual(merged?.recordingStartedAt, "2026-12-08T11:24:53.101+00:00")
        XCTAssertEqual(merged?.recordingRate, 1.008)
    }

    private func playing(songStart: Date, recordingStart: Date?, rate: Double? = nil) -> Station {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return Station(
            id: 1, slug: "eldad", title: "Eldad", order: 0, thumbnailUrl: nil, totalListeners: 10,
            stationStreams: [StationStream(order: 0, type: "HLS", streamUrl: "https://x/eldad/index.m3u8")],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: NowPlaying(
                id: 1,
                timestamp: formatter.string(from: songStart),
                song: Song(id: 5, name: "Har", thumbnailUrl: nil, artist: nil),
                recordingStartedAt: recordingStart.map(formatter.string(from:)),
                recordingRate: rate
            ),
            reviewsStats: nil, stationType: nil, playlistItems: nil, hlsDvrStreamUrl: nil
        )
    }

    // MARK: - The flag through the history

    /// A song shown from the history (the audio's clock) keeps its lyrics
    /// button: the play keeps the flag when its reports merge.
    func test_a_play_keeps_has_lyrics_when_its_reports_merge() {
        let start = Date(timeIntervalSince1970: 1_793_400_000)
        let fromHistory = SongEntry(title: "Har", artist: "Elim", songId: 5, timestamp: start, hasLyrics: true)
        let fromScreen = SongEntry(title: "Har", artist: "Elim", timestamp: start.addingTimeInterval(4))

        let merged = SongTimeline.collapsingRepeats([fromScreen, fromHistory])

        XCTAssertEqual(merged.count, 1)
        XCTAssertTrue(merged[0].hasLyrics)
        XCTAssertEqual(merged[0].songId, 5)
    }

    // MARK: - Loading

    @MainActor
    func test_lyrics_load_once_and_a_failed_load_is_tried_again() async {
        var calls = 0
        var fails = true
        let store = SongLyricsStore { _ in
            calls += 1
            if fails { throw APIError.http(503) }
            return SongLyrics(lyrics: "Har", synced: nil)
        }

        await store.load(songId: 5)
        XCTAssertEqual(store.entries[5], .failed)

        fails = false
        await store.load(songId: 5)
        await store.load(songId: 5)
        XCTAssertEqual(store.entries[5], .loaded(SongLyrics(lyrics: "Har", synced: nil)))
        XCTAssertEqual(calls, 2)

        await store.load(songId: 0)
        XCTAssertEqual(calls, 2, "no song, no request")
    }
}
