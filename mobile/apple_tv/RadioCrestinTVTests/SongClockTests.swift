import XCTest
@testable import RadioCrestinTV

/// What the listener sees about the song follows what they hear: on an HLS
/// station played behind live, the title and "Melodii recente" follow the
/// audio while it plays, connects and is paused; a direct stream follows
/// the live timeline. A tune-in starts with the song the station's card
/// shows, and follows the audio from that song on. And the sync engine
/// never loses the fetch at the audio's moment.
///
/// `AppState` loads from a stubbed API, and its providers stand in for the
/// audio engine. It reports listening nowhere, so a test can tune in with
/// `selectStation`; others make a station the current one directly.
@MainActor
final class SongClockTests: XCTestCase {

    private let stationId = 7

    private static let historyPath = "/api/v1/stations-metadata-history"

    /// An `AppState` on its own defaults and the stubbed API, in `mode`.
    private func makeAppState(_ mode: SeekMode = .twoMinutes) -> AppState {
        let suite = "SongClockTests.\(UUID().uuidString)"
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
        }
        let appState = AppState(
            repository: StubAPIProtocol.repository(),
            defaults: UserDefaults(suiteName: suite) ?? .standard,
            catalogCache: StationCatalogCache(fileURL: nil),
            reportListening: { _, _ in }
        )
        appState.seekMode = mode
        return appState
    }

    /// The paths asked for since `count` requests.
    private func paths(after count: Int) -> [String] {
        StubAPIProtocol.requestedURLs.dropFirst(count).map(\.path)
    }

    /// Waits until the song history was asked for `times` times since
    /// `count` requests.
    private func historyFetched(
        _ times: Int = 1,
        after count: Int
    ) async -> Bool {
        await eventually {
            paths(after: count).filter { $0 == Self.historyPath }.count >= times
        }
    }

    /// The API's timestamp of the moment `seconds` ago.
    private func stamp(ago seconds: TimeInterval) -> String {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter.string(from: Date().addingTimeInterval(-seconds))
    }

    /// Radio Eldad, HLS with an MP3 fallback, playing `song` since
    /// `startedAgo` seconds as the catalog says.
    private func eldad(song: String, startedAgo: TimeInterval) -> Station {
        radio(id: stationId, slug: "eldad", song: song, startedAgo: startedAgo)
    }

    /// A radio station like Eldad, HLS with an MP3 fallback (`stationType`
    /// "tv" makes it a TV station).
    private func radio(
        id: Int,
        slug: String,
        song: String,
        songId: Int = 1,
        startedAgo: TimeInterval,
        stationType: String? = nil
    ) -> Station {
        Station(
            id: id,
            slug: slug,
            title: slug.capitalized,
            order: 0,
            thumbnailUrl: nil,
            totalListeners: 10,
            stationStreams: [
                StationStream(order: 0, type: "HLS",
                              streamUrl: "https://x/eldad/index.m3u8"),
                StationStream(order: 1, type: "MP3",
                              streamUrl: "https://x/eldad.mp3"),
            ],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: NowPlaying(
                id: 1,
                timestamp: stamp(ago: startedAgo),
                song: Song(id: songId, name: song, thumbnailUrl: nil, artist: nil)
            ),
            reviewsStats: nil,
            stationType: stationType,
            playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }

    /// Eldad's entry in a live `/stations-metadata` payload.
    private func live(
        song: String,
        songId: Int = 2,
        listeners: Int = 12,
        startedAgo: TimeInterval
    ) -> [String: Any] {
        [
            "id": stationId,
            "uptime": ["is_up": true],
            "now_playing": [
                "timestamp": stamp(ago: startedAgo),
                "listeners": listeners,
                "song": ["id": songId, "name": song],
            ],
        ]
    }

    /// Makes `station` the one playing, as the engine reports it: its song
    /// following HLS audio heard `heardLag` seconds behind live (nil while
    /// nothing is heard yet: a tune-in), or paused where the audio was at
    /// `pausedAt`, or with `followsHls` false, the live timeline (a direct
    /// stream), paused at `pausedAt` too.
    private func play(
        _ station: Station,
        in appState: AppState,
        followsHls: Bool = true,
        heardLag: TimeInterval? = nil,
        pausedAt: Date? = nil
    ) {
        appState.followsHlsAudioProvider = { followsHls }
        appState.hlsHeardDateProvider = {
            guard followsHls else { return nil }
            return pausedAt ?? heardLag.map { Date().addingTimeInterval(-$0) }
        }
        appState.directStreamPausedAtProvider = {
            followsHls ? nil : pausedAt
        }
        appState.isPlaybackPaused = pausedAt != nil
        appState.currentStation = station
    }

    private func recentTitles(_ appState: AppState) -> [String] {
        appState.songHistory.entries(for: "eldad").map(\.title)
    }

    private func query(_ name: String, of url: URL?) -> String? {
        url.flatMap { URLComponents(url: $0, resolvingAgainstBaseURL: false) }?
            .queryItems?.first { $0.name == name }?.value
    }

    // MARK: - Paused (review C2)

    /// A pause drops the item, and the next sync took the live song the
    /// audio, two minutes behind, had not reached.
    func test_pausing_keeps_the_song_the_audio_was_in() async throws {
        let appState = makeAppState()
        let station = eldad(song: "A", startedAgo: 200)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        play(station, in: appState, heardLag: 120)
        try StubAPIProtocol.serveMetadata([live(song: "B", startedAgo: 60)])

        await appState.enqueueSync(.periodic)

        XCTAssertEqual(appState.currentStation?.songTitle, "A")
        XCTAssertEqual(recentTitles(appState), ["A"])
    }

    /// Waiting to reconnect, the audio the reconnect rejoins moves on with
    /// the clock.
    func test_a_station_reconnecting_moves_on_when_its_audio_would_have() async throws {
        let appState = makeAppState()
        let station = eldad(song: "A", startedAgo: 400)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        play(station, in: appState, heardLag: 120)
        try StubAPIProtocol.serveMetadata([live(song: "B", startedAgo: 150)])

        await appState.enqueueSync(.periodic)

        XCTAssertEqual(appState.currentStation?.songTitle, "B")
    }

    /// Final check, round 2: paused, a full refresh (back to the app) put
    /// the song the audio would have reached by then on screen and in the
    /// system's Now Playing, a song never heard. Paused, the song shown
    /// stays the one heard, as in Apple Music.
    func test_a_paused_station_keeps_its_song_through_a_full_refresh() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "A", startedAgo: 400)])
        await appState.loadStations()
        let station = try XCTUnwrap(appState.stations.first)
        play(station, in: appState, pausedAt: Date().addingTimeInterval(-300))
        try StubAPIProtocol.serve([eldad(song: "B", startedAgo: 150)])

        await appState.enqueueSync(.appResumed)

        XCTAssertEqual(appState.currentStation?.songTitle, "A")
    }

    func test_a_direct_stream_follows_the_live_song() async throws {
        let appState = makeAppState()
        let station = eldad(song: "A", startedAgo: 200)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        play(station, in: appState, followsHls: false)
        try StubAPIProtocol.serveMetadata([live(song: "B", startedAgo: 60)])

        await appState.enqueueSync(.periodic)

        XCTAssertEqual(appState.currentStation?.songTitle, "B")
    }

    /// Check, round 6: a paused MP3 station showed the song the live
    /// timeline moved to, on screen and in the system's Now Playing, and
    /// moved the one heard to "Melodii recente". Paused, a direct stream
    /// keeps the song heard; resumed, it plays live again.
    func test_a_paused_direct_stream_keeps_the_song_heard() async throws {
        let appState = makeAppState()
        let station = eldad(song: "A", startedAgo: 200)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        play(station, in: appState, followsHls: false,
             pausedAt: Date().addingTimeInterval(-30))
        try StubAPIProtocol.serveMetadata([live(song: "B", startedAgo: 10)])

        await appState.enqueueSync(.periodic)

        XCTAssertEqual(appState.currentStation?.songTitle, "A")
        XCTAssertEqual(recentTitles(appState), ["A"])

        play(appState.currentStation ?? station, in: appState, followsHls: false)
        await appState.refreshMetadataNow()

        XCTAssertEqual(appState.currentStation?.songTitle, "B")
    }

    /// The song that started before the pause was heard, even when the
    /// poll brought it only after.
    func test_a_paused_direct_stream_takes_the_song_it_was_paused_in() async throws {
        let appState = makeAppState()
        let station = eldad(song: "A", startedAgo: 200)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        play(station, in: appState, followsHls: false,
             pausedAt: Date().addingTimeInterval(-5))
        try StubAPIProtocol.serveMetadata([live(song: "B", startedAgo: 10)])

        await appState.enqueueSync(.periodic)

        XCTAssertEqual(appState.currentStation?.songTitle, "B")
    }

    // MARK: - Tuning in

    /// The user pressed a card that showed a song with its picture, and
    /// the card turned to the song before it, with the station's logo:
    /// two minutes behind live, the audio was still in that one. A
    /// tune-in keeps the song its card shows, also when it began within
    /// the 21 s the audio's start can fall in (125 s ago).
    func test_a_tune_in_keeps_the_song_its_card_shows() async throws {
        for age in [60.0, 125] {
            let appState = makeAppState()
            try StubAPIProtocol.serve([eldad(song: "L", startedAgo: age)])
            await appState.loadStations()
            appState.songHistory.seed([
                SongEntry(title: "L", artist: "",
                          timestamp: Date().addingTimeInterval(-age)),
                SongEntry(title: "P", artist: "",
                          timestamp: Date().addingTimeInterval(-300)),
            ], for: "eldad")
            let listed = try XCTUnwrap(appState.stations.first)

            appState.selectStation(listed)

            XCTAssertEqual(appState.currentStation?.songTitle, "L", "\(age)")
            XCTAssertEqual(appState.currentStation?.nowPlaying,
                           listed.nowPlaying, "\(age)")
            XCTAssertEqual(appState.stations.first?.nowPlaying,
                           listed.nowPlaying, "its card, \(age)")
        }
    }

    /// The answer for the audio's moment names the song before it: the
    /// song tuned in to stays.
    func test_the_song_tuned_in_to_stays_while_the_audio_is_before_it() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "L", startedAgo: 60)])
        await appState.loadStations()
        let before = StubAPIProtocol.requestedURLs.count
        appState.selectStation(try XCTUnwrap(appState.stations.first))
        let refreshed = await tuneInRefreshed(appState, after: before)
        XCTAssertTrue(refreshed)
        XCTAssertEqual(appState.currentStation?.songTitle, "L")

        try StubAPIProtocol.serveMetadata([live(song: "P", startedAgo: 300)])
        playsHls(in: appState, heardLag: 120)
        await appState.refreshMetadataNow()

        XCTAssertEqual(appState.currentStation?.songTitle, "L")
    }

    /// From the song tuned in to on, the station's song follows its audio:
    /// the next one shows when the audio reaches it, not when it goes
    /// live.
    func test_past_the_song_tuned_in_to_the_song_follows_the_audio() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "L", startedAgo: 60)])
        await appState.loadStations()
        let before = StubAPIProtocol.requestedURLs.count
        appState.selectStation(try XCTUnwrap(appState.stations.first))
        let refreshed = await tuneInRefreshed(appState, after: before)
        XCTAssertTrue(refreshed)
        try StubAPIProtocol.serveMetadata([live(song: "M", startedAgo: 20)])

        play(try XCTUnwrap(appState.currentStation), in: appState,
             heardLag: 30)
        await appState.enqueueSync(.periodic)
        XCTAssertEqual(appState.currentStation?.songTitle, "L")

        play(try XCTUnwrap(appState.currentStation), in: appState,
             heardLag: 10)
        await appState.enqueueSync(.periodic)
        XCTAssertEqual(appState.currentStation?.songTitle, "M")
    }

    // MARK: - The cards follow the buffer (the listening timeline)

    /// Two minutes behind live, a tune-in to a station is heard in the song
    /// it played 2 minutes ago: its card shows that song, not the live one
    /// the listener would hear only later.
    func test_a_station_not_playing_shows_the_song_a_tune_in_plays() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "M", startedAgo: 60)])
        try StubAPIProtocol.serveMetadata([live(song: "M", startedAgo: 60)])
        try StubAPIProtocol.servePastMetadata(
            [live(song: "L", startedAgo: 400)],
            until: Date().addingTimeInterval(-100)
        )

        await appState.loadStations()

        XCTAssertEqual(appState.stations.first?.songTitle, "L")
    }

    /// The listening rows are up to a minute old: a live song that started
    /// before the moment a tune-in is heard at shows at once.
    func test_a_live_song_a_tune_in_has_reached_shows_on_the_card() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "M", startedAgo: 200)])
        try StubAPIProtocol.serveMetadata([live(song: "M", startedAgo: 200)])
        try StubAPIProtocol.servePastMetadata(
            [live(song: "L", startedAgo: 400)],
            until: Date().addingTimeInterval(-100)
        )

        await appState.loadStations()

        XCTAssertEqual(appState.stations.first?.songTitle, "M")
    }

    /// The tune-in starts with the song the card shows, the one heard.
    func test_a_tune_in_starts_with_the_song_heard_behind_live() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "M", startedAgo: 60)])
        try StubAPIProtocol.serveMetadata([live(song: "M", startedAgo: 60)])
        try StubAPIProtocol.servePastMetadata(
            [live(song: "L", startedAgo: 400)],
            until: Date().addingTimeInterval(-100)
        )
        await appState.loadStations()

        appState.selectStation(try XCTUnwrap(appState.stations.first))

        XCTAssertEqual(appState.currentStation?.songTitle, "L")
    }

    /// A station heard live (a direct stream) shows its live song.
    func test_a_direct_stream_station_shows_its_live_song() async throws {
        let appState = makeAppState()
        var station = eldad(song: "M", startedAgo: 60)
        station = Station(
            id: station.id, slug: station.slug, title: station.title,
            order: 0, thumbnailUrl: nil, totalListeners: 10,
            stationStreams: [
                StationStream(order: 0, type: "MP3",
                              streamUrl: "https://x/eldad.mp3"),
            ],
            uptime: station.uptime, nowPlaying: station.nowPlaying,
            reviewsStats: nil, stationType: nil, playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
        try StubAPIProtocol.serve([station])
        try StubAPIProtocol.serveMetadata([live(song: "M", startedAgo: 60)])
        try StubAPIProtocol.servePastMetadata(
            [live(song: "L", startedAgo: 400)],
            until: Date().addingTimeInterval(-100)
        )

        await appState.loadStations()

        XCTAssertEqual(appState.stations.first?.songTitle, "M")
    }

    /// A live diff names a station only in the minute or two after its
    /// song changed, before a listener two minutes behind gets there. The
    /// title still moves on when the audio reaches the song, with no fetch
    /// at the audio's moment (reported on Radio Vocea Creștinilor: the
    /// title stayed on "Esti Domnul Meu").
    func test_two_minutes_behind_the_live_song_shows_once_the_audio_reaches_it() async throws {
        try await assertLiveSongShowsOnceReached(
            mode: .twoMinutes, startedAgo: 60, lagBefore: 135, lagAfter: 30
        )
    }

    func test_five_minutes_behind_the_live_song_shows_once_the_audio_reaches_it() async throws {
        try await assertLiveSongShowsOnceReached(
            mode: .fiveMinutes, startedAgo: 200, lagBefore: 315, lagAfter: 150
        )
    }

    /// In `mode`, a live song that started `startedAgo` seconds ago comes
    /// in one diff while the audio, `lagBefore` behind live, is still in the
    /// song before; the next diffs leave the station out, with no fetch at
    /// the audio's moment, and the audio gets to `lagAfter` behind live,
    /// past the song's start.
    private func assertLiveSongShowsOnceReached(
        mode: SeekMode,
        startedAgo: TimeInterval,
        lagBefore: TimeInterval,
        lagAfter: TimeInterval,
        line: UInt = #line
    ) async throws {
        let appState = makeAppState(mode)
        try StubAPIProtocol.serve([eldad(song: "L", startedAgo: 900)])
        await appState.loadStations()
        let before = StubAPIProtocol.requestedURLs.count
        appState.selectStation(try XCTUnwrap(appState.stations.first))
        let refreshed = await tuneInRefreshed(appState, after: before)
        XCTAssertTrue(refreshed, line: line)

        play(try XCTUnwrap(appState.currentStation), in: appState,
             heardLag: lagBefore)
        try StubAPIProtocol.serveMetadata([
            live(song: "M", startedAgo: startedAgo),
        ])
        await appState.enqueueSync(.periodic)
        XCTAssertEqual(appState.currentStation?.songTitle, "L", line: line)

        try StubAPIProtocol.serveMetadata([])
        play(try XCTUnwrap(appState.currentStation), in: appState,
             heardLag: lagAfter)
        await appState.enqueueSync(.periodic)

        XCTAssertEqual(appState.currentStation?.songTitle, "M", line: line)
    }

    /// Two minutes behind live, a song that started a minute ago, after
    /// the tune-in, is still ahead of the listener: no song, rather than
    /// one that flips back.
    func test_a_song_ahead_of_the_audio_is_not_shown() async throws {
        let appState = makeAppState()
        let station = eldad(song: "L", startedAgo: 60)
        try StubAPIProtocol.serve([station])
        play(station, in: appState)

        await appState.loadStations()

        XCTAssertEqual(appState.currentStation?.songTitle, "")
        XCTAssertEqual(recentTitles(appState), [])
    }

    func test_the_play_the_history_puts_the_audio_in_is_shown() async throws {
        let appState = makeAppState()
        let station = eldad(song: "L", startedAgo: 60)
        appState.songHistory.seed([
            SongEntry(title: "L", artist: "",
                      timestamp: Date().addingTimeInterval(-60)),
            SongEntry(title: "P", artist: "",
                      timestamp: Date().addingTimeInterval(-300)),
        ], for: "eldad")
        try StubAPIProtocol.serve([station])
        play(station, in: appState)

        await appState.loadStations()

        XCTAssertEqual(appState.currentStation?.songTitle, "P")
        XCTAssertEqual(recentTitles(appState), ["P"])
    }

    /// Review, round 2: opened again, the playing station took the copy
    /// it was opened with, whose live song the audio had not reached, and
    /// the next merge took it back.
    func test_opening_the_playing_station_again_keeps_its_song() async throws {
        let appState = makeAppState()
        let station = eldad(song: "L", startedAgo: 60)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        appState.selectStation(station)
        XCTAssertEqual(appState.currentStation?.songTitle, "L")

        appState.selectStation(eldad(song: "M", startedAgo: 10))

        XCTAssertEqual(appState.currentStation?.songTitle, "L")
        XCTAssertEqual(recentTitles(appState), ["L"])
    }

    // MARK: - The station's history at a tune-in

    /// Final check, round 2: the song a tune-in shows was recorded before
    /// the fetch was decided and counted as history, so the history was
    /// never fetched and "Melodii recente" stayed empty all session.
    func test_a_tune_in_that_shows_a_song_fetches_the_station_history() async throws {
        let appState = makeAppState(.instant)
        let station = eldad(song: "L", startedAgo: 60)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        let before = StubAPIProtocol.requestedURLs.count

        appState.selectStation(station)

        XCTAssertEqual(appState.currentStation?.songTitle, "L")
        let fetched = await historyFetched(after: before)
        XCTAssertTrue(fetched, "\(paths(after: before))")
    }

    /// Tunes in to `station` and waits until the tune-in's history fetch
    /// and full refresh, and whatever they started, are done.
    private func tuneIn(_ station: Station, in appState: AppState) async {
        let before = StubAPIProtocol.requestedURLs.count
        appState.selectStation(station)
        let fetched = await historyFetched(after: before)
        // The refresh's sync, not `isLoading`: that is only the first load.
        let isIdle = await eventually { !appState.isSyncing }
        await letQueuedWorkRun()
        XCTAssertTrue(fetched && isIdle, "\(paths(after: before))")
    }

    /// A history the API did not answer at the tune-in (out of reach) is
    /// asked for again at the next sync, until it comes.
    func test_a_history_fetch_that_went_unanswered_is_tried_again_at_the_next_sync() async throws {
        let appState = makeAppState()
        let station = eldad(song: "L", startedAgo: 60)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        StubAPIProtocol.setUnreachable(Self.historyPath)
        await tuneIn(station, in: appState)
        StubAPIProtocol.setUnreachable(Self.historyPath, false)
        let before = StubAPIProtocol.requestedURLs.count

        await appState.enqueueSync(.periodic)

        let again = await historyFetched(after: before)
        XCTAssertTrue(again, "\(paths(after: before))")
    }

    /// Review, round 3: an answer that is no history (the API answers a
    /// station it does not know with an error) blanked the station all
    /// session. It is asked for again at the next tune-in, not at every
    /// sync.
    func test_a_history_the_api_refused_is_asked_again_at_the_next_tune_in() async throws {
        let appState = makeAppState()
        let station = eldad(song: "L", startedAgo: 60)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        // The stub answers the history with 404.
        await tuneIn(station, in: appState)
        let before = StubAPIProtocol.requestedURLs.count

        await appState.enqueueSync(.periodic)
        await letQueuedWorkRun()
        XCTAssertFalse(paths(after: before).contains(Self.historyPath))

        appState.selectStation(station)

        let again = await historyFetched(after: before)
        XCTAssertTrue(again, "\(paths(after: before))")
    }

    func test_a_current_history_is_not_fetched_again() async throws {
        let appState = makeAppState()
        let station = eldad(song: "L", startedAgo: 60)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        appState.songHistory.seed([], for: "eldad")
        let before = StubAPIProtocol.requestedURLs.count

        appState.selectStation(station)
        await appState.enqueueSync(.periodic)
        await letQueuedWorkRun()

        XCTAssertFalse(paths(after: before).contains(Self.historyPath))
    }

    /// Review, round 3: opened again hours later, a station kept the plays
    /// of its last visit under the song now on, with the gap between.
    func test_a_history_loaded_long_ago_is_fetched_again_at_a_tune_in() async throws {
        let appState = makeAppState()
        let station = eldad(song: "L", startedAgo: 60)
        try StubAPIProtocol.serve([station])
        await appState.loadStations()
        appState.songHistory.seed(
            [], for: "eldad", at: Date().addingTimeInterval(-11 * 60)
        )
        let before = StubAPIProtocol.requestedURLs.count

        appState.selectStation(station)

        let fetched = await historyFetched(after: before)
        XCTAssertTrue(fetched, "\(paths(after: before))")
    }

    /// Live, the audio is at most 30 s behind: a song a minute old is heard.
    func test_live_mode_shows_a_song_the_audio_can_have_reached() async throws {
        let appState = makeAppState(.instant)
        let station = eldad(song: "L", startedAgo: 60)
        try StubAPIProtocol.serve([station])
        play(station, in: appState)

        await appState.loadStations()

        XCTAssertEqual(appState.currentStation?.songTitle, "L")
    }

    // MARK: - "Melodii recente" times (review C1)

    /// How far behind live the heard clock is at this moment.
    private func heardLag(_ appState: AppState) -> TimeInterval {
        let now = Date()
        return now.timeIntervalSince(appState.heardClock.heardNow(at: now))
    }

    /// The times count back from where the title's clock puts the audio:
    /// the middle of the estimate while it connects (135 s to 114 s behind
    /// live in the 2 minute mode), how far behind live it is heard while
    /// it plays, now on the live clock.
    func test_the_heard_clock_is_the_song_clocks() {
        let appState = makeAppState()
        let station = eldad(song: "A", startedAgo: 200)
        XCTAssertEqual(appState.heardClock, .behindLive(0), "nothing playing")

        play(station, in: appState)
        XCTAssertEqual(heardLag(appState), 124.5, accuracy: 1)

        play(station, in: appState, heardLag: 121.5)
        XCTAssertEqual(heardLag(appState), 121.5, accuracy: 1)

        play(station, in: appState, followsHls: false)
        XCTAssertEqual(appState.heardClock, .behindLive(0))

        appState.seekMode = .instant
        play(station, in: appState)
        XCTAssertEqual(heardLag(appState), 22.5, accuracy: 1)

        appState.seekMode = .fiveMinutes
        XCTAssertEqual(heardLag(appState), 304.5, accuracy: 1)
    }

    /// Check, round 6: paused, the times climbed a minute and fell back
    /// with every poll: the lag behind live, read at a redraw, grew while
    /// the 10 s timer counted back from it. Paused, they count back from
    /// the moment the audio stopped at.
    func test_paused_the_times_count_back_from_where_the_audio_stopped() {
        let appState = makeAppState()
        let station = eldad(song: "A", startedAgo: 200)
        let pausedAt = Date().addingTimeInterval(-300)
        let later = Date().addingTimeInterval(600)

        play(station, in: appState, pausedAt: pausedAt)
        XCTAssertEqual(appState.heardClock, .stopped(at: pausedAt))
        XCTAssertEqual(appState.heardClock.heardNow(at: later), pausedAt)

        play(station, in: appState, followsHls: false, pausedAt: pausedAt)
        XCTAssertEqual(appState.heardClock, .stopped(at: pausedAt))
    }

    // MARK: - The fetch at the audio's moment (review C4)

    /// An audio event in the 10-minute window was promoted to a full
    /// refresh, which asks about the live timeline: the song the audio had
    /// just reached waited for the next change.
    func test_an_audio_event_after_the_full_refresh_window_asks_about_the_audio() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "A", startedAgo: 200)])
        await appState.loadStations()
        appState.hlsPlaybackTimestampProvider = { 1_793_395_780 }
        appState.lastFullRefresh = Date().addingTimeInterval(-11 * 60)
        let before = StubAPIProtocol.requestedURLs.count

        await appState.refreshMetadataNow()

        let requests = Array(StubAPIProtocol.requestedURLs.dropFirst(before))
        XCTAssertEqual(requests.map(\.path), ["/api/v1/stations-metadata"])
        XCTAssertEqual(query("timestamp", of: requests.first), "1793395780")
    }

    /// Final check, round 2: the API out of reach as the audio reached a
    /// song change, and nothing asked again: the title waited for the
    /// next change.
    func test_an_audio_fetch_that_failed_is_asked_again_at_the_next_tick() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "A", startedAgo: 200)])
        await appState.loadStations()
        appState.hlsPlaybackTimestampProvider = { 1_793_395_780 }
        appState.isPlayingHlsProvider = { true }
        StubAPIProtocol.setUnreachable("/api/v1/stations-metadata")
        await appState.refreshMetadataNow()
        StubAPIProtocol.setUnreachable("/api/v1/stations-metadata", false)
        let before = StubAPIProtocol.requestedURLs.count

        await appState.enqueueSync(.periodic)

        let aligned = StubAPIProtocol.requestedURLs.dropFirst(before).filter {
            query("timestamp", of: $0) == "1793395780"
        }
        XCTAssertEqual(aligned.map(\.path), ["/api/v1/stations-metadata"])
    }

    func test_the_periodic_tick_runs_the_full_refresh_that_is_due() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "A", startedAgo: 200)])
        await appState.loadStations()
        appState.lastFullRefresh = Date().addingTimeInterval(-11 * 60)
        let before = StubAPIProtocol.requestedURLs.count

        await appState.enqueueSync(.periodic)

        let paths = StubAPIProtocol.requestedURLs.dropFirst(before).map(\.path)
        XCTAssertTrue(paths.contains("/api/v1/stations"), "\(paths)")
    }

    /// An audio event that came while a sync ran and a full refresh was
    /// queued coalesced into it and was lost: a full refresh fetches only
    /// the live timeline.
    func test_an_audio_event_is_not_lost_behind_a_queued_full_refresh() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "A", startedAgo: 200)])
        await appState.loadStations()
        appState.hlsPlaybackTimestampProvider = { 1_793_395_780 }
        StubAPIProtocol.answer(after: 0.3)
        let before = StubAPIProtocol.requestedURLs.count
        let inFlight = Task { await appState.enqueueSync(.appResumed) }
        let isSyncing = await eventually { appState.isSyncing }
        XCTAssertTrue(isSyncing)

        await appState.enqueueSync(.stationPlayed)
        await appState.refreshMetadataNow()
        await inFlight.value

        let aligned = StubAPIProtocol.requestedURLs.dropFirst(before).filter {
            query("timestamp", of: $0) == "1793395780"
        }
        XCTAssertEqual(aligned.map(\.path), ["/api/v1/stations-metadata"])
    }

    /// Review, round 7: a direct stream's audio start asked for a diff from
    /// the last audio fetch. One made while the stream was paused left out
    /// the station, whose song had changed before it, and the song heard
    /// before the pause stayed after the resume.
    func test_a_direct_streams_audio_start_asks_for_the_whole_live_timeline() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "A", startedAgo: 200)])
        await appState.loadStations()
        appState.hlsPlaybackTimestampProvider = { roundedTimestamp() - 30 }
        await appState.refreshMetadataNow()
        appState.hlsPlaybackTimestampProvider = { nil }
        let before = StubAPIProtocol.requestedURLs.count

        await appState.refreshMetadataNow()

        let requests = Array(StubAPIProtocol.requestedURLs.dropFirst(before))
        XCTAssertEqual(requests.map(\.path), ["/api/v1/stations-metadata"])
        XCTAssertNil(query("changes_from_timestamp", of: requests.first))
    }

    // MARK: - Quick station changes

    /// Review, round 9: the answer for the audio of the station playing
    /// before a quick next was taken as the next station's own, which
    /// showed a song from the wrong moment, then the right one.
    func test_an_audio_answer_for_the_station_before_is_not_the_next_ones() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([
            eldad(song: "A", startedAgo: 600),
            radio(id: 2, slug: "b", song: "L", startedAgo: 600),
        ])
        await appState.loadStations()
        let first = try XCTUnwrap(appState.stations.first { $0.id == stationId })
        let next = try XCTUnwrap(appState.stations.first { $0.id == 2 })
        let before = StubAPIProtocol.requestedURLs.count
        appState.selectStation(first)
        let refreshed = await tuneInRefreshed(appState, after: before)
        XCTAssertTrue(refreshed)
        // The answer for that moment, which names another, newer song
        // for the next station.
        try StubAPIProtocol.serveMetadata([
            ["id": 2, "uptime": ["is_up": true], "now_playing": [
                "timestamp": stamp(ago: 125), "song": ["id": 7, "name": "X"],
            ]],
        ])
        playsHls(in: appState, heardLag: 120)
        StubAPIProtocol.answer(after: 0.3)
        let asked = StubAPIProtocol.requestedURLs.count
        let fetch = Task { await appState.refreshMetadataNow() }
        let sent = await eventually {
            StubAPIProtocol.requestedURLs.count > asked
        }
        XCTAssertTrue(sent)

        appState.hlsHeardDateProvider = { nil }
        appState.selectStation(next)
        await fetch.value

        XCTAssertEqual(appState.currentStation?.id, 2)
        XCTAssertEqual(appState.currentStation?.songTitle, "L")
    }

    /// The fetch at the audio's moment is a diff from the last one, which
    /// names only the stations whose song changed since. That cursor was
    /// the station before's: with the refresh at the tune-in failed (the
    /// only thing that reset it), the next station's first fetch was a diff
    /// from the other one's moment and left it out, its song not shown.
    func test_a_tune_ins_first_audio_fetch_is_not_a_diff_from_the_station_before() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([
            eldad(song: "A", startedAgo: 600),
            radio(id: 2, slug: "b", song: "L", startedAgo: 600),
        ])
        await appState.loadStations()
        let first = try XCTUnwrap(appState.stations.first { $0.id == stationId })
        let next = try XCTUnwrap(appState.stations.first { $0.id == 2 })
        var before = StubAPIProtocol.requestedURLs.count
        appState.selectStation(first)
        var refreshed = await tuneInRefreshed(appState, after: before)
        XCTAssertTrue(refreshed)
        let moment = roundedTimestamp(at: Date().addingTimeInterval(-120))
        appState.followsHlsAudioProvider = { true }
        appState.hlsPlaybackTimestampProvider = { moment }
        await appState.refreshMetadataNow()

        StubAPIProtocol.setUnreachable("/api/v1/stations")
        before = StubAPIProtocol.requestedURLs.count
        appState.selectStation(next)
        refreshed = await tuneInRefreshed(appState, after: before)
        XCTAssertTrue(refreshed)
        appState.hlsPlaybackTimestampProvider = { moment + 20 }
        let asked = StubAPIProtocol.requestedURLs.count
        await appState.refreshMetadataNow()

        let fetch = StubAPIProtocol.requestedURLs.dropFirst(asked).first {
            query("timestamp", of: $0) == "\(moment + 20)"
        }
        XCTAssertNotNil(fetch)
        XCTAssertNil(query("changes_from_timestamp", of: fetch))
    }

    /// Review, round 8: a resume still connecting counted the times on
    /// from where the audio stopped, and they climbed a minute and fell
    /// back at each redraw, as they did while paused.
    func test_a_resume_still_connecting_keeps_the_times_where_the_audio_stopped() {
        let appState = makeAppState()
        let pausedAt = Date().addingTimeInterval(-300)
        play(eldad(song: "A", startedAgo: 200), in: appState,
             followsHls: false, pausedAt: pausedAt)

        appState.isPlaybackPaused = false
        appState.audioStoppedAtProvider = { pausedAt }

        XCTAssertEqual(appState.heardClock, .stopped(at: pausedAt))
    }

    /// Waits until the refresh a tune-in asks for has run, answered or not.
    private func tuneInRefreshed(
        _ appState: AppState,
        after count: Int
    ) async -> Bool {
        // Done once its sync is: `isLoading` is only the first load, and a
        // refresh asked for during the sync waits for it to end.
        await eventually {
            self.paths(after: count).contains("/api/v1/stations")
                && !appState.isSyncing
        }
    }

    /// The engine plays the current station's HLS stream, heard `heardLag`
    /// seconds behind live.
    private func playsHls(in appState: AppState, heardLag: TimeInterval) {
        appState.followsHlsAudioProvider = { true }
        appState.hlsHeardDateProvider = { Date().addingTimeInterval(-heardLag) }
        appState.hlsPlaybackTimestampProvider = {
            roundedTimestamp(at: Date().addingTimeInterval(-heardLag))
        }
    }

    // MARK: - Previous / next list the recent songs at once (round 6)

    /// The station's history comes only after the tune-in. The live songs
    /// seen meanwhile already stand under the one its card shows.
    func test_a_tune_in_lists_the_songs_the_live_payloads_recorded() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([eldad(song: "P", startedAgo: 300)])
        await appState.loadStations()
        try StubAPIProtocol.serveMetadata([live(song: "L", startedAgo: 60)])
        await appState.enqueueSync(.periodic)
        let station = try XCTUnwrap(appState.stations.first)

        appState.selectStation(station)

        XCTAssertEqual(appState.currentStation?.songTitle, "L")
        XCTAssertEqual(recentTitles(appState), ["L", "P"])
    }

    /// Check, round 6: a like of a song taken from the history went out
    /// without its id, as a review of the station.
    func test_a_song_from_the_history_keeps_its_api_id() async throws {
        let appState = makeAppState()
        let station = eldad(song: "L", startedAgo: 60)
        appState.songHistory.seed([
            SongEntry(title: "L", artist: "", songId: 2,
                      timestamp: Date().addingTimeInterval(-60)),
            SongEntry(title: "P", artist: "", songId: 41636,
                      timestamp: Date().addingTimeInterval(-300)),
        ], for: "eldad")
        try StubAPIProtocol.serve([station])
        play(station, in: appState)

        await appState.loadStations()

        XCTAssertEqual(appState.currentStation?.songTitle, "P")
        XCTAssertEqual(appState.currentStation?.nowPlaying?.song?.id, 41636)
    }

    /// A payload that only brings the song's id is shown: the like buttons
    /// name the song by it.
    func test_a_payload_that_brings_the_song_id_is_shown() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([
            radio(id: stationId, slug: "eldad", song: "A", songId: 0,
                  startedAgo: 200),
        ])
        await appState.loadStations()
        // Nothing else changes: the same song, listeners and uptime.
        try StubAPIProtocol.serveMetadata([
            live(song: "A", songId: 9, listeners: 10, startedAgo: 200),
        ])

        await appState.enqueueSync(.periodic)

        XCTAssertEqual(appState.stations.first?.nowPlaying?.song?.id, 9)
    }

    func test_a_tune_in_loads_the_histories_of_the_stations_beside_it() async throws {
        let appState = makeAppState()
        let stations = ["a", "b", "c"].enumerated().map {
            radio(id: $0.offset + 1, slug: $0.element, song: "S",
                  startedAgo: 60)
        }
        try StubAPIProtocol.serve(stations)
        await appState.loadStations()
        let before = StubAPIProtocol.requestedURLs.count

        appState.selectStation(stations[1], browsingOrder: [1, 2, 3])

        let all = await historyFetched(3, after: before)
        let slugs = StubAPIProtocol.requestedURLs.dropFirst(before)
            .filter { $0.path == Self.historyPath }
            .compactMap { query("station_slug", of: $0) }
        XCTAssertTrue(all, "\(slugs)")
        XCTAssertEqual(slugs.first, "b", "the station tuned in first")
        XCTAssertEqual(Set(slugs), ["a", "b", "c"])
    }

    /// The history requests since `count` requests, by station.
    private func historySlugs(after count: Int) -> [String] {
        StubAPIProtocol.requestedURLs.dropFirst(count)
            .filter { $0.path == Self.historyPath }
            .compactMap { query("station_slug", of: $0) }
    }

    /// Review, round 8: with the API out of reach, every tune-in asked
    /// again for the history of the station beside it. Round 9: one such
    /// request lost to a network drop left that station without its
    /// preload for the whole session.
    func test_a_neighbours_history_out_of_reach_is_asked_again_once_the_api_answers() async throws {
        let appState = makeAppState()
        let stations = ["a", "b"].enumerated().map {
            radio(id: $0.offset + 1, slug: $0.element, song: "S",
                  startedAgo: 60)
        }
        try StubAPIProtocol.serve(stations)
        await appState.loadStations()
        for path in [Self.historyPath, "/api/v1/stations"] {
            StubAPIProtocol.setUnreachable(path)
        }
        let before = StubAPIProtocol.requestedURLs.count
        appState.selectStation(stations[0], browsingOrder: [1, 2])
        let asked = await historyFetched(2, after: before)
        await letQueuedWorkRun()
        XCTAssertTrue(asked, "\(historySlugs(after: before))")

        appState.selectStation(stations[0], browsingOrder: [1, 2])
        let askedItsOwn = await historyFetched(3, after: before)
        await letQueuedWorkRun()
        XCTAssertTrue(askedItsOwn)
        XCTAssertEqual(
            historySlugs(after: before), ["a", "b", "a"],
            "not the one beside it while it is out of reach"
        )

        for path in [Self.historyPath, "/api/v1/stations"] {
            StubAPIProtocol.setUnreachable(path, false)
        }
        await appState.enqueueSync(.periodic)
        appState.selectStation(stations[0], browsingOrder: [1, 2])

        let again = await eventually {
            self.historySlugs(after: before).filter { $0 == "b" }.count == 2
        }
        XCTAssertTrue(again, "\(historySlugs(after: before))")
    }

    /// Check, round 9: in a grid of two, next and previous are the same
    /// station, whose history a tune-in asked for twice.
    func test_a_neighbour_on_both_sides_has_its_history_asked_for_once() async throws {
        let appState = makeAppState()
        let stations = ["a", "b"].enumerated().map {
            radio(id: $0.offset + 1, slug: $0.element, song: "S",
                  startedAgo: 60)
        }
        try StubAPIProtocol.serve(stations)
        await appState.loadStations()
        let before = StubAPIProtocol.requestedURLs.count

        appState.selectStation(stations[0], browsingOrder: [1, 2])

        let both = await historyFetched(2, after: before)
        await letQueuedWorkRun()
        let slugs = StubAPIProtocol.requestedURLs.dropFirst(before)
            .filter { $0.path == Self.historyPath }
            .compactMap { query("station_slug", of: $0) }
        XCTAssertTrue(both, "\(slugs)")
        XCTAssertEqual(slugs, ["a", "b"])
    }

    /// TV and playlist stations show no songs: their histories are not
    /// fetched for previous / next.
    func test_only_the_radio_stations_beside_it_have_their_histories_loaded() async throws {
        let appState = makeAppState()
        let stations = [
            radio(id: 1, slug: "a", song: "S", startedAgo: 60,
                  stationType: "tv"),
            radio(id: 2, slug: "b", song: "S", startedAgo: 60),
            radio(id: 3, slug: "c", song: "S", startedAgo: 60),
        ]
        try StubAPIProtocol.serve(stations)
        await appState.loadStations()
        let before = StubAPIProtocol.requestedURLs.count

        appState.selectStation(stations[1], browsingOrder: [1, 2, 3])

        let both = await historyFetched(2, after: before)
        await letQueuedWorkRun()
        let slugs = StubAPIProtocol.requestedURLs.dropFirst(before)
            .filter { $0.path == Self.historyPath }
            .compactMap { query("station_slug", of: $0) }
        XCTAssertTrue(both, "\(slugs)")
        XCTAssertEqual(Set(slugs), ["b", "c"])
    }

    // MARK: - Direct streams and stale songs (round 6)

    /// A direct stream is heard live and its song changes come only with
    /// the poll: every 15 s while it plays, every minute otherwise.
    func test_the_poll_runs_every_15_s_while_a_direct_stream_plays() {
        XCTAssertTrue(AppState.isPeriodicSyncDue(afterWakes: 1, playingDirectStream: true))
        XCTAssertFalse(AppState.isPeriodicSyncDue(afterWakes: 3, playingDirectStream: false))
        XCTAssertTrue(AppState.isPeriodicSyncDue(afterWakes: 4, playingDirectStream: false))
    }

    /// The faster poll is for a radio station's direct stream while it
    /// plays: not while HLS plays, while paused, or for TV.
    func test_the_faster_poll_is_for_a_playing_direct_stream() {
        let appState = makeAppState()
        var isPlaying = true
        var followsHls = false
        appState.isPlayingProvider = { isPlaying }
        appState.followsHlsAudioProvider = { followsHls }
        appState.currentStation = eldad(song: "A", startedAgo: 60)
        XCTAssertTrue(appState.isPlayingDirectStream)

        followsHls = true
        XCTAssertFalse(appState.isPlayingDirectStream, "HLS")

        followsHls = false
        isPlaying = false
        XCTAssertFalse(appState.isPlayingDirectStream, "paused")

        isPlaying = true
        appState.currentStation = radio(id: 9, slug: "tv", song: "",
                                        startedAgo: 60, stationType: "tv")
        XCTAssertFalse(appState.isPlayingDirectStream, "TV")
    }

    /// RVE Oradea Muzică kept its last song, 10.7 hours old, as playing.
    func test_a_now_playing_hours_old_is_no_song() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([
            eldad(song: "Astept la usa mea", startedAgo: 10.7 * 3600),
        ])

        await appState.loadStations()

        XCTAssertEqual(appState.stations.first?.songTitle, "")
    }

    /// RVE Sibiu showed Durch die Bibel, set 181 days before, as its song.
    func test_a_now_playing_months_old_is_no_song() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serve([
            eldad(song: "Durch die Bibel", startedAgo: 181 * 24 * 3600),
        ])

        await appState.loadStations()

        let station = try XCTUnwrap(appState.stations.first)
        XCTAssertNil(station.nowPlaying, "its picture included")
        XCTAssertEqual(station.songTitle, "")
    }
}
