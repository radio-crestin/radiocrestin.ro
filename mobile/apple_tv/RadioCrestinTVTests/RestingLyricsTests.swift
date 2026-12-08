import XCTest
@testable import RadioCrestinTV

/// The lyrics on the resting screen: the setting that shows them, the
/// window of synced lines around the one sung, and the verses' paging.
@MainActor
final class RestingLyricsTests: XCTestCase {
    private func freshDefaults(_ name: String = #function) -> UserDefaults {
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        return defaults
    }

    // MARK: - "Versuri pe ecranul de redare"

    func test_the_lyrics_show_on_the_resting_screen_by_default() {
        XCTAssertTrue(AmbientSettings(defaults: freshDefaults()).showsRestingLyrics)
    }

    func test_turned_off_they_stay_off_after_a_relaunch() {
        let defaults = freshDefaults()
        AmbientSettings(defaults: defaults).showsRestingLyrics = false

        XCTAssertFalse(AmbientSettings(defaults: defaults).showsRestingLyrics)
    }

    func test_default_values_turn_them_back_on() {
        let defaults = freshDefaults()
        let settings = AmbientSettings(defaults: defaults)
        settings.showsRestingLyrics = false

        settings.resetToDefaults()

        XCTAssertTrue(settings.showsRestingLyrics)
        XCTAssertTrue(AmbientSettings(defaults: defaults).showsRestingLyrics)
    }

    func test_a_reset_of_the_stored_settings_clears_it() {
        let defaults = freshDefaults()
        AmbientSettings(defaults: defaults).showsRestingLyrics = false

        SettingsDefaults.reset(defaults)

        XCTAssertNil(defaults.object(forKey: "tv.restingLyrics"))
        XCTAssertTrue(AmbientSettings(defaults: defaults).showsRestingLyrics)
    }

    // MARK: - The window of synced lines

    func test_the_introduction_shows_the_first_lines_waiting() {
        XCTAssertEqual(LyricsWindow.lines(around: nil, count: 20), 0..<4)
        XCTAssertEqual(LyricsWindow.distance(of: 0, from: nil), 1, "the first line comes next")
    }

    func test_the_window_holds_the_line_sung_before_and_three_after() {
        XCTAssertEqual(LyricsWindow.lines(around: 0, count: 20), 0..<4)
        XCTAssertEqual(LyricsWindow.lines(around: 1, count: 20), 0..<5)
        XCTAssertEqual(LyricsWindow.lines(around: 7, count: 20), 6..<11)
    }

    func test_the_window_moves_a_line_at_a_time() {
        let before = LyricsWindow.lines(around: 7, count: 20)
        let after = LyricsWindow.lines(around: 8, count: 20)

        XCTAssertEqual(after.lowerBound - before.lowerBound, 1)
        XCTAssertEqual(after.upperBound - before.upperBound, 1)
        XCTAssertEqual(after.count, 5, "five lines on screen")
    }

    func test_the_last_lines_stay_after_the_song_ends() {
        XCTAssertEqual(LyricsWindow.lines(around: 19, count: 20), 18..<20)
        XCTAssertEqual(LyricsWindow.lines(around: 40, count: 20), 18..<20, "past the last line")
    }

    func test_short_or_empty_lyrics_never_reach_past_their_lines() {
        XCTAssertEqual(LyricsWindow.lines(around: nil, count: 2), 0..<2)
        XCTAssertEqual(LyricsWindow.lines(around: 1, count: 2), 0..<2)
        XCTAssertEqual(LyricsWindow.lines(around: 3, count: 0), 0..<0)
        XCTAssertEqual(LyricsWindow.lines(around: nil, count: 0), 0..<0)
    }

    func test_the_sung_line_is_the_brightest_and_the_next_ones_fade() {
        let sung = LyricsWindow.opacity(atDistance: 0)
        let next = LyricsWindow.opacity(atDistance: 1)
        let later = LyricsWindow.opacity(atDistance: 2)
        let last = LyricsWindow.opacity(atDistance: 3)
        let justSung = LyricsWindow.opacity(atDistance: -1)

        XCTAssertEqual(sung, 1)
        XCTAssertGreaterThan(sung, next)
        XCTAssertGreaterThan(next, later)
        XCTAssertGreaterThan(later, last)
        XCTAssertLessThan(justSung, next, "the line sung is behind the listener")
    }

    /// The window follows the line sung where the listener is in the song,
    /// whatever the buffer: two minutes behind live, the song that started
    /// 150 s ago live is at its line sung at 30 s.
    func test_the_window_follows_the_audio_the_listener_hears() {
        let lines = (0..<20).map { LyricLine(time: TimeInterval($0) * 4 + 8, text: "Line \($0)") }
        let now = Date(timeIntervalSince1970: 1_793_400_000)

        let elapsed = LyricsTiming.elapsed(
            songStart: now.addingTimeInterval(-150), heardClock: .behindLive(120), at: now
        ) ?? .nan
        let sung = LyricsTiming.currentLine(at: elapsed, in: lines)

        XCTAssertEqual(sung, 5)
        XCTAssertEqual(LyricsWindow.lines(around: sung, count: lines.count), 4..<9)
    }

    // MARK: - Verses without times

    func test_verses_page_every_few_seconds_and_start_again_after_the_last() {
        let every = VersePaging.interval

        XCTAssertEqual(VersePaging.verse(at: 0, count: 3), 0)
        XCTAssertEqual(VersePaging.verse(at: every - 0.1, count: 3), 0)
        XCTAssertEqual(VersePaging.verse(at: every, count: 3), 1)
        XCTAssertEqual(VersePaging.verse(at: every * 2.5, count: 3), 2)
        XCTAssertEqual(VersePaging.verse(at: every * 3, count: 3), 0, "from the first again")
    }

    func test_a_verse_stays_long_enough_to_read_from_the_sofa() {
        XCTAssertGreaterThanOrEqual(VersePaging.interval, 8)
        XCTAssertLessThanOrEqual(VersePaging.interval, 10)
    }

    func test_paging_before_the_song_or_without_verses_stays_on_the_first() {
        XCTAssertEqual(VersePaging.verse(at: -30, count: 4), 0)
        XCTAssertEqual(VersePaging.verse(at: 100, count: 0), 0)
        XCTAssertEqual(VersePaging.verse(at: .nan, count: 4), 0)
    }
}
