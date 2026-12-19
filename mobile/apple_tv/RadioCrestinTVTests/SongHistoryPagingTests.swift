import XCTest
@testable import RadioCrestinTV

/// "Melodii recente" pages in older hours as the listener moves down:
/// whole-hour ranges, the stop rule, the merge, one request at a time.
@MainActor
final class SongHistoryPagingTests: XCTestCase {
    private let hour = SongHistoryPaging.hour

    /// 20 minutes past a whole hour (2026-12-06 10:20 UTC).
    private let now = Date(timeIntervalSince1970: 499_042 * 3600 + 20 * 60)

    private func at(_ hours: Double, from date: Date) -> Date {
        date.addingTimeInterval(hours * 3600)
    }

    private var tenOClock: Date { SongHistoryPaging.wholeHour(atOrBefore: now) }

    // MARK: - Ranges

    func test_the_first_older_range_runs_between_whole_hours_back_from_the_last_hour() throws {
        let paging = SongHistoryPaging(seededAt: now, foundSongs: true)
        // The last hour reaches back to 09:20: the range is 08:00 to 10:00.
        let range = try XCTUnwrap(paging.nextRange(now: now))
        XCTAssertEqual(range.start, at(-2, from: tenOClock))
        XCTAssertEqual(range.end, tenOClock)
    }

    func test_after_the_first_range_each_is_the_whole_hour_before() throws {
        var paging = SongHistoryPaging(seededAt: now, foundSongs: true)
        let first = try XCTUnwrap(paging.begin(now: now))
        paging.finish(first, newPlays: 4)
        XCTAssertEqual(paging.reach, at(-2, from: tenOClock))

        let second = try XCTUnwrap(paging.begin(now: now))
        XCTAssertEqual(second, DateInterval(start: at(-3, from: tenOClock), end: at(-2, from: tenOClock)))
        paging.finish(second, newPlays: 1)
        XCTAssertEqual(paging.nextRange(now: now)?.start, at(-4, from: tenOClock))
    }

    func test_a_range_ends_settled_before_now() throws {
        // The last hour began 30 s past 10:00: 11:00 is still to come.
        let justPast = at(1, from: tenOClock).addingTimeInterval(30)
        let paging = SongHistoryPaging(seededAt: justPast, foundSongs: true)
        let range = try XCTUnwrap(paging.nextRange(now: justPast))
        XCTAssertEqual(range.start, at(-1, from: tenOClock))
        XCTAssertEqual(range.end, justPast.addingTimeInterval(-SongHistoryPaging.settling))
    }

    // MARK: - When it stops

    func test_three_hours_without_a_song_stop_the_paging() throws {
        var paging = SongHistoryPaging(seededAt: now, foundSongs: true)
        let first = try XCTUnwrap(paging.begin(now: now))   // 08:00-10:00, 1 h 20 new
        paging.finish(first, newPlays: 0)
        let second = try XCTUnwrap(paging.begin(now: now))  // 07:00-08:00
        paging.finish(second, newPlays: 0)
        XCTAssertFalse(paging.isExhausted, "2 h 20 min without a song")
        let third = try XCTUnwrap(paging.begin(now: now))   // 06:00-07:00
        paging.finish(third, newPlays: 0)
        XCTAssertTrue(paging.isExhausted)
        XCTAssertNil(paging.begin(now: now))
    }

    func test_a_song_starts_the_silence_again() throws {
        var paging = SongHistoryPaging(seededAt: now, foundSongs: false)
        let first = try XCTUnwrap(paging.begin(now: now))
        paging.finish(first, newPlays: 0)
        XCTAssertEqual(paging.silence, hour + 80 * 60)
        let second = try XCTUnwrap(paging.begin(now: now))
        paging.finish(second, newPlays: 2)
        XCTAssertEqual(paging.silence, 0)
        XCTAssertFalse(paging.isExhausted)
    }

    func test_an_empty_last_hour_counts_toward_the_silence() {
        let paging = SongHistoryPaging(seededAt: now, foundSongs: false)
        XCTAssertEqual(paging.silence, hour)
    }

    func test_the_paging_stops_24_hours_back() throws {
        var paging = SongHistoryPaging(seededAt: now, foundSongs: true)
        var ranges = 0
        while let range = paging.begin(now: now) {
            paging.finish(range, newPlays: 3)
            ranges += 1
        }
        XCTAssertTrue(paging.isExhausted)
        XCTAssertLessThanOrEqual(paging.reach, at(-24, from: now))
        XCTAssertGreaterThan(paging.reach, at(-25, from: now))
        XCTAssertEqual(ranges, 23, "08:00-10:00, then one hour each")
    }

    // MARK: - One at a time

    func test_no_second_range_while_one_is_on_its_way() throws {
        var paging = SongHistoryPaging(seededAt: now, foundSongs: true)
        let range = try XCTUnwrap(paging.begin(now: now))
        XCTAssertNil(paging.begin(now: now))
        paging.fail()
        XCTAssertEqual(paging.begin(now: now), range, "a failed range is asked for again")
    }

    func test_the_store_begins_one_page_at_a_time_per_station() {
        let store = SongHistoryStore()
        XCTAssertNil(store.beginOlderPage(for: "s", at: now), "no history yet")
        store.seed([play("A", minutesAgo: 10)], for: "s", at: now)
        store.seed([play("B", minutesAgo: 10)], for: "t", at: now)

        XCTAssertNotNil(store.beginOlderPage(for: "s", at: now))
        XCTAssertTrue(store.isLoadingOlder(for: "s"))
        XCTAssertNil(store.beginOlderPage(for: "s", at: now))
        XCTAssertNotNil(store.beginOlderPage(for: "t", at: now), "another station")
        store.olderPageFailed(for: "s")
        XCTAssertFalse(store.isLoadingOlder(for: "s"))
        XCTAssertNotNil(store.beginOlderPage(for: "s", at: now))
    }

    // MARK: - Merge

    private func play(_ title: String, minutesAgo: Double, artist: String = "A") -> SongEntry {
        SongEntry(title: title, artist: artist, timestamp: now.addingTimeInterval(-minutesAgo * 60))
    }

    func test_an_older_page_goes_under_the_list_without_duplicates() throws {
        let store = SongHistoryStore()
        store.seed([play("C", minutesAgo: 10), play("B", minutesAgo: 40)], for: "s", at: now)
        let range = try XCTUnwrap(store.beginOlderPage(for: "s", at: now))
        // The range overlaps the last hour: B comes again.
        let added = store.appendOlder(
            [play("B", minutesAgo: 40), play("A", minutesAgo: 75), play("Z", minutesAgo: 110)],
            covering: range, for: "s"
        )
        XCTAssertEqual(added, 2)
        XCTAssertEqual(store.entries(for: "s").map(\.title), ["C", "B", "A", "Z"])
        XCTAssertFalse(store.isLoadingOlder(for: "s"))
    }

    func test_the_rows_held_keep_their_ids_as_older_ones_come_in() throws {
        let store = SongHistoryStore()
        store.seed([play("C", minutesAgo: 10), play("B", minutesAgo: 40)], for: "s", at: now)
        let before = store.entries(for: "s").map(\.id)
        let range = try XCTUnwrap(store.beginOlderPage(for: "s", at: now))
        store.appendOlder([play("B", minutesAgo: 40), play("A", minutesAgo: 75)],
                          covering: range, for: "s")
        XCTAssertEqual(Array(store.entries(for: "s").map(\.id).prefix(2)), before)
    }

    func test_the_list_goes_past_the_timeline_capacity() throws {
        let store = SongHistoryStore()
        let lastHour = (0..<15).map { play("Now\($0)", minutesAgo: Double($0) * 4) }
        store.seed(lastHour, for: "s", at: now)
        let range = try XCTUnwrap(store.beginOlderPage(for: "s", at: now))
        let older = (0..<15).map { play("Old\($0)", minutesAgo: 80 + Double($0) * 4) }
        store.appendOlder(older, covering: range, for: "s")
        let titles = store.entries(for: "s").map(\.title)
        XCTAssertEqual(titles.count, 30)
        XCTAssertEqual(titles.first, "Now0")
        XCTAssertEqual(titles.last, "Old14")
    }

    func test_a_song_heard_live_keeps_the_older_songs_under_it() throws {
        let store = SongHistoryStore()
        store.seed([play("B", minutesAgo: 10)], for: "s", at: now)
        let range = try XCTUnwrap(store.beginOlderPage(for: "s", at: now))
        store.appendOlder([play("A", minutesAgo: 90)], covering: range, for: "s")
        store.record(songTitle: "C", artist: "A", startedAt: now, for: "s")
        XCTAssertEqual(store.entries(for: "s").map(\.title), ["C", "B", "A"])
    }

    func test_a_history_that_meets_the_last_keeps_the_older_songs() throws {
        let store = SongHistoryStore()
        store.seed([play("B", minutesAgo: 10)], for: "s", at: now)
        let range = try XCTUnwrap(store.beginOlderPage(for: "s", at: now))
        store.appendOlder([play("A", minutesAgo: 90)], covering: range, for: "s")
        let reach = store.pagings["s"]?.reach

        let later = now.addingTimeInterval(15 * 60)
        store.seed([SongEntry(title: "C", artist: "A", timestamp: later.addingTimeInterval(-60)),
                    play("B", minutesAgo: 10)], for: "s", at: later)
        XCTAssertEqual(store.entries(for: "s").map(\.title), ["C", "B", "A"])
        XCTAssertEqual(store.pagings["s"]?.reach, reach)
    }

    func test_a_history_after_a_gap_starts_the_list_and_the_paging_again() throws {
        let store = SongHistoryStore()
        store.seed([play("B", minutesAgo: 10)], for: "s", at: now)
        let range = try XCTUnwrap(store.beginOlderPage(for: "s", at: now))

        // Five hours later the station is opened again while that range
        // is still on its way.
        let later = now.addingTimeInterval(5 * hour)
        store.seed([SongEntry(title: "N", artist: "A", timestamp: later.addingTimeInterval(-60))],
                   for: "s", at: later)
        XCTAssertEqual(store.appendOlder([play("A", minutesAgo: 90)], covering: range, for: "s"), 0,
                       "a range of the old paging is dropped")
        XCTAssertEqual(store.entries(for: "s").map(\.title), ["N"])
        XCTAssertEqual(store.pagings["s"]?.reach, later.addingTimeInterval(-hour))
    }

    // MARK: - AppState

    private func makeAppState() -> AppState {
        let suite = "SongHistoryPagingTests.\(UUID().uuidString)"
        addTeardownBlock {
            UserDefaults().removePersistentDomain(forName: suite)
            StubAPIProtocol.reset()
        }
        return AppState(
            repository: StubAPIProtocol.repository(),
            defaults: UserDefaults(suiteName: suite) ?? .standard,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
    }

    private func historyItem(_ title: String, at date: Date) -> [String: Any] {
        [
            "timestamp": ISO8601DateFormatter().string(from: date),
            "song": ["id": title.hashValue & 0xFFFF, "name": title,
                     "artist": ["id": 1, "name": "Artist"]],
        ]
    }

    private func olderRequests() -> [URL] {
        StubAPIProtocol.requestedURLs.filter {
            $0.query?.contains("from_timestamp") == true
        }
    }

    func test_near_the_end_the_hour_before_is_fetched_once_at_a_time() async throws {
        let appState = makeAppState()
        let seededAt = Date()
        try StubAPIProtocol.serveHistory([historyItem("Last", at: seededAt.addingTimeInterval(-600))])
        await appState.loadSongHistoryIfNeeded(for: "s")
        let range = try XCTUnwrap(appState.songHistory.pagings["s"]?.nextRange(now: Date()))
        try StubAPIProtocol.serveHistory(
            [historyItem("Older", at: range.start.addingTimeInterval(600))], from: range.start
        )

        StubAPIProtocol.answer(after: 0.3)
        async let first: Void = appState.loadOlderSongHistory(for: "s")
        async let second: Void = appState.loadOlderSongHistory(for: "s")
        _ = await (first, second)

        let requests = olderRequests()
        XCTAssertEqual(requests.count, 1)
        let query = try XCTUnwrap(requests.first?.query)
        XCTAssertTrue(query.contains("from_timestamp=\(Int(range.start.timeIntervalSince1970))"))
        XCTAssertTrue(query.contains("to_timestamp=\(Int(range.end.timeIntervalSince1970))"))
        XCTAssertEqual(appState.songHistory.entries(for: "s").map(\.title), ["Last", "Older"])
    }

    func test_hours_without_a_song_are_passed_until_one_brings_songs() async throws {
        let appState = makeAppState()
        try StubAPIProtocol.serveHistory([historyItem("Last", at: Date().addingTimeInterval(-600))])
        await appState.loadSongHistoryIfNeeded(for: "s")
        let firstRange = try XCTUnwrap(appState.songHistory.pagings["s"]?.nextRange(now: Date()))
        // The first older range is empty; the hour before it has a song.
        try StubAPIProtocol.serveHistory([], from: firstRange.start)
        let hourBefore = firstRange.start.addingTimeInterval(-hour)
        try StubAPIProtocol.serveHistory(
            [historyItem("Older", at: hourBefore.addingTimeInterval(60))], from: hourBefore
        )

        await appState.loadOlderSongHistory(for: "s")

        XCTAssertEqual(olderRequests().count, 2)
        XCTAssertEqual(appState.songHistory.entries(for: "s").map(\.title), ["Last", "Older"])
        XCTAssertEqual(appState.songHistory.pagings["s"]?.silence, 0)
    }
}
