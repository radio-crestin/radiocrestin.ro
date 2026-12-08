import XCTest
@testable import RadioCrestinTV

/// The lyrics on the resting screen: the setting that shows them, the sung
/// line and the next one, the lines' fitting, and the plain lyrics' pages.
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

    // MARK: - The lyrics switch in the Settings menu

    /// The menu's row turns the words on the playing screen off and on
    /// (the user: "the verses button should have two states"; "move verse
    /// display in the settings menu"): the same value as Settings' row,
    /// kept after a relaunch.
    func test_the_menu_row_turns_the_words_off_and_on_as_settings_row() {
        let defaults = freshDefaults()
        let settings = AmbientSettings(defaults: defaults)

        LyricsToggle.press(settings)
        XCTAssertFalse(settings.showsRestingLyrics)
        XCTAssertFalse(AmbientSettings(defaults: defaults).showsRestingLyrics, "Settings' row")

        LyricsToggle.press(settings)
        XCTAssertTrue(settings.showsRestingLyrics)
        XCTAssertTrue(AmbientSettings(defaults: defaults).showsRestingLyrics)
    }

    /// "by default it should be enabled": on once for a TV the old button
    /// had turned off, then the listener's choice again.
    func test_the_words_are_on_once_as_the_switch_moves_into_the_menu() {
        let defaults = freshDefaults()
        defaults.set(false, forKey: "tv.restingLyrics")
        let moved = AmbientSettings(defaults: defaults)
        XCTAssertTrue(moved.showsRestingLyrics)

        LyricsToggle.press(moved)
        XCTAssertFalse(AmbientSettings(defaults: defaults).showsRestingLyrics,
                       "turned off afterwards, it stays off")
    }

    func test_the_menu_row_is_named_for_what_a_press_does() {
        XCTAssertEqual(LyricsToggle.name(isOn: true), "Ascunde versurile")
        XCTAssertEqual(LyricsToggle.name(isOn: false), "Arată versurile")
    }

    func test_the_menu_row_is_filled_while_the_words_show() {
        XCTAssertEqual(LyricsToggle.icon(isOn: true), "quote.bubble.fill")
        XCTAssertEqual(LyricsToggle.icon(isOn: false), "quote.bubble")
    }

    // MARK: - The sung line and the next one

    func test_the_introduction_shows_the_first_line_waiting() {
        XCTAssertEqual(LyricsWindow.lines(around: nil, count: 20), 0..<1)
        XCTAssertEqual(LyricsWindow.distance(of: 0, from: nil), 1, "the first line comes next")
    }

    func test_only_the_sung_line_and_the_next_one_show() {
        XCTAssertEqual(LyricsWindow.lines(around: 0, count: 20), 0..<2)
        XCTAssertEqual(LyricsWindow.lines(around: 7, count: 20), 7..<9)
    }

    func test_the_window_moves_a_line_at_a_time() {
        let before = LyricsWindow.lines(around: 7, count: 20)
        let after = LyricsWindow.lines(around: 8, count: 20)

        XCTAssertEqual(after.lowerBound, before.lowerBound + 1, "the sung line leaves")
        XCTAssertEqual(after.lowerBound, before.upperBound - 1, "the next one takes its place")
    }

    func test_the_last_line_stays_after_the_song_ends() {
        XCTAssertEqual(LyricsWindow.lines(around: 19, count: 20), 19..<20)
        XCTAssertEqual(LyricsWindow.lines(around: 40, count: 20), 19..<20, "past the last line")
    }

    func test_empty_lyrics_show_nothing() {
        XCTAssertEqual(LyricsWindow.lines(around: 3, count: 0), 0..<0)
        XCTAssertEqual(LyricsWindow.lines(around: nil, count: 0), 0..<0)
    }

    func test_the_sung_line_is_bright_and_the_next_one_faint() {
        XCTAssertEqual(LyricsWindow.opacity(atDistance: 0), 1)
        XCTAssertGreaterThan(LyricsWindow.opacity(atDistance: 1), 0)
        XCTAssertLessThan(LyricsWindow.opacity(atDistance: 1), 0.5)
        XCTAssertEqual(LyricsWindow.opacity(atDistance: -1), 0, "the line sung leaves")
        XCTAssertEqual(LyricsWindow.opacity(atDistance: 2), 0)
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
        XCTAssertEqual(LyricsWindow.lines(around: sung, count: lines.count), 5..<7)
    }

    // MARK: - One line, never wrapped anew

    private let room = AmbientLyrics.width

    func test_a_short_line_is_set_at_the_sung_size() {
        XCTAssertEqual(LyricLineFit.fontSize(for: "Domnul este Păstorul meu:", room: room),
                       LyricLineFit.sungSize)
    }

    func test_the_sung_size_reads_across_the_room() {
        XCTAssertGreaterThanOrEqual(LyricLineFit.sungSize, 56)
        XCTAssertLessThanOrEqual(LyricLineFit.sungSize, 72)
    }

    /// A line too long for one line at the sung size is set smaller, and
    /// stays on one line, sung or not.
    func test_a_long_line_is_set_smaller_to_stay_on_one_line() {
        let line = "Și voi locui în Casa Domnului până la sfârșitul zilelor mele"
        XCTAssertGreaterThan(LyricLineFit.textWidth(line, size: LyricLineFit.sungSize), room,
                             "too long at the sung size")

        let size = LyricLineFit.fontSize(for: line, room: room)

        XCTAssertLessThan(size, LyricLineFit.sungSize)
        XCTAssertGreaterThanOrEqual(size, LyricLineFit.minimumSize)
        XCTAssertEqual(LyricLineFit.lineCount(line, size: size, room: room), 1)
    }

    /// Being sung scales a line, never lays it out anew: it keeps its
    /// line breaks from faint to sung (the user: "make sure that it's not
    /// wrapping on next line when highlighted").
    func test_a_line_keeps_its_line_breaks_sung_or_not() {
        let lines = [
            "nu voi duce lipsă de nimic.",
            "Și voi locui în Casa Domnului până la sfârșitul zilelor mele",
            String(repeating: "Aleluia, slavă Domnului în ceruri! ", count: 4),
        ]
        for line in lines {
            let size = LyricLineFit.fontSize(for: line, room: room)
            let faint = LyricLineFit.lineCount(line, size: size, room: room)
            let sung = LyricLineFit.lineCount(line, size: size, room: room)
            XCTAssertEqual(faint, sung, line)
            XCTAssertLessThan(LyricLineFit.scale(isSung: false), LyricLineFit.scale(isSung: true))
            XCTAssertEqual(LyricLineFit.scale(isSung: true), 1, "the sung line at its layout size")
        }
    }

    func test_a_line_too_long_even_at_the_minimum_takes_two_lines_not_less() {
        let line = String(repeating: "Aleluia, slavă Domnului în ceruri! ", count: 4)
        let size = LyricLineFit.fontSize(for: line, room: room)

        XCTAssertEqual(size, LyricLineFit.minimumSize)
        XCTAssertEqual(LyricLineFit.lineCount(line, size: size, room: room), 2)
    }

    // MARK: - Timed or not

    /// "Într-o iesle ne-nsemnată": LRCLIB has its words without times, 19
    /// lines with no blank line between verses (the user: "the lyrics are
    /// not synced at verse but it's displayed"). The playing screen shows
    /// them two lines at a time, never as lines that follow the singing.
    func test_lyrics_without_times_show_as_pages_never_as_timed_lines() {
        let words = (1...19).map { "Rândul \($0)" }.joined(separator: "\n")
        let lyrics = SongLyrics(lyrics: words, synced: nil)

        guard case .pages(let pages)? = RestingWords.of(lyrics, songStart: .now) else {
            return XCTFail("shown as timed lines")
        }
        XCTAssertEqual(pages.count, 10)
        XCTAssertTrue(pages.allSatisfy { $0.count <= PlainLyricsPages.linesPerPage })
        XCTAssertEqual(pages.flatMap { $0 }.count, 19, "every line, once")
    }

    func test_timed_lyrics_follow_the_song_once_its_start_is_known() {
        let lines = [LyricLine(time: 8, text: "Unu"), LyricLine(time: 12, text: "Doi")]
        let start = Date(timeIntervalSince1970: 1_793_400_000)
        let lyrics = SongLyrics(lyrics: "Unu\nDoi", synced: lines)

        XCTAssertEqual(RestingWords.of(lyrics, songStart: start), .synced(lines, songStart: start))
        XCTAssertEqual(RestingWords.of(lyrics, songStart: nil), .pages([["Unu", "Doi"]]),
                       "without the song's start, they cannot follow it")
    }

    func test_timed_lyrics_alone_read_as_pages_without_the_songs_start() {
        let lines = [LyricLine(time: 8, text: "Unu"), LyricLine(time: 12, text: "Doi"),
                     LyricLine(time: 16, text: "Trei")]

        XCTAssertEqual(RestingWords.of(SongLyrics(lyrics: nil, synced: lines), songStart: nil),
                       .pages([["Unu", "Doi"], ["Trei"]]))
    }

    func test_empty_lyrics_show_nothing_on_the_resting_screen() {
        XCTAssertNil(RestingWords.of(SongLyrics(lyrics: "  \n", synced: []), songStart: .now))
    }

    // MARK: - Lyrics without times

    func test_plain_lyrics_page_a_line_or_two_and_never_across_verses() {
        let pages = PlainLyricsPages.pages(of: [
            "Unu\nDoi\nTrei",
            "Patru\n\n  Cinci  ",
        ])

        XCTAssertEqual(pages, [["Unu", "Doi"], ["Trei"], ["Patru", "Cinci"]])
    }

    func test_pages_turn_every_few_seconds_and_start_again_after_the_last() {
        let every = PlainLyricsPages.interval

        XCTAssertEqual(PlainLyricsPages.page(at: 0, count: 3), 0)
        XCTAssertEqual(PlainLyricsPages.page(at: every - 0.1, count: 3), 0)
        XCTAssertEqual(PlainLyricsPages.page(at: every, count: 3), 1)
        XCTAssertEqual(PlainLyricsPages.page(at: every * 2.5, count: 3), 2)
        XCTAssertEqual(PlainLyricsPages.page(at: every * 3, count: 3), 0, "from the first again")
    }

    func test_a_page_stays_long_enough_to_read_two_lines_from_the_sofa() {
        XCTAssertGreaterThanOrEqual(PlainLyricsPages.interval, 6)
        XCTAssertLessThanOrEqual(PlainLyricsPages.interval, 10)
    }

    func test_paging_before_the_song_or_without_pages_stays_on_the_first() {
        XCTAssertEqual(PlainLyricsPages.page(at: -30, count: 4), 0)
        XCTAssertEqual(PlainLyricsPages.page(at: 100, count: 0), 0)
        XCTAssertEqual(PlainLyricsPages.page(at: .nan, count: 4), 0)
    }
}
