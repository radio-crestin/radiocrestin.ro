import XCTest
@testable import RadioCrestinTV

/// The lyrics on the resting screen: the setting and the button that show
/// them, when a line comes, the three lines in sight, their one size and
/// their scroll, and the plain lyrics' pages.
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

    // MARK: - A line comes before it is sung

    private func lines(at times: [TimeInterval]) -> [LyricLine] {
        times.enumerated().map { LyricLine(time: $1, text: "Line \($0)") }
    }

    func test_the_lead_gives_a_couple_of_seconds_to_read_a_line_first() {
        XCTAssertGreaterThanOrEqual(LyricsLead.lead, 1.5)
        XCTAssertLessThanOrEqual(LyricsLead.lead, 3)
    }

    /// After a long line the next one comes the whole lead early.
    func test_after_a_long_line_the_next_comes_the_whole_lead_early() {
        let song = lines(at: [10, 20, 30])

        XCTAssertEqual(LyricsLead.comesAt(1, in: song), 20 - LyricsLead.lead)
        XCTAssertEqual(LyricsLead.shownLine(at: 17.9, in: song), 0)
        XCTAssertEqual(LyricsLead.shownLine(at: 18, in: song), 1)
    }

    /// A short line is not left before it is half sung: after a line of
    /// 1.5 s, the next comes 0.75 s early, not 2 s.
    func test_after_a_short_line_the_next_waits_until_it_is_half_sung() {
        let song = lines(at: [10, 11.5, 20])

        XCTAssertEqual(LyricsLead.comesAt(1, in: song), 10.75)
        XCTAssertEqual(LyricsLead.shownLine(at: 10.7, in: song), 0)
        XCTAssertEqual(LyricsLead.shownLine(at: 10.75, in: song), 1)
    }

    /// Lines one second apart: each comes half a second early and stays
    /// its whole second, never skipped.
    func test_a_run_of_short_lines_shows_each_one_in_turn() {
        let song = lines(at: [10, 11, 12, 13, 14])

        for index in 1..<song.count {
            let comes = LyricsLead.comesAt(index, in: song)
            XCTAssertEqual(comes, song[index].time - 0.5, "line \(index)")
            XCTAssertEqual(LyricsLead.shownLine(at: comes + 0.01, in: song), index)
        }
    }

    func test_a_line_never_comes_later_than_it_is_sung() {
        let song = lines(at: [3, 4, 4.2, 9, 30, 30.5, 60])

        for index in song.indices {
            XCTAssertLessThanOrEqual(LyricsLead.comesAt(index, in: song), song[index].time)
            XCTAssertEqual(LyricsLead.shownLine(at: song[index].time, in: song), index)
        }
    }

    func test_the_first_line_comes_the_lead_early_and_the_last_stays() {
        let song = lines(at: [10, 20, 30])

        XCTAssertNil(LyricsLead.shownLine(at: 7.9, in: song), "the introduction")
        XCTAssertEqual(LyricsLead.shownLine(at: 8, in: song), 0)
        XCTAssertEqual(LyricsLead.comesAt(2, in: song), 28)
        XCTAssertEqual(LyricsLead.shownLine(at: 600, in: song), 2, "past the end")
    }

    /// The lead is on the heard time: 119 s behind live, the song
    /// that started 150 s ago live is 31 s in: line 5 (sung at 28 s) is
    /// sung, and line 6 (at 32 s) shows already, since 30 s.
    func test_the_lead_counts_from_the_audio_the_listener_hears() {
        let song = (0..<20).map { LyricLine(time: TimeInterval($0) * 4 + 8, text: "Line \($0)") }
        let now = Date(timeIntervalSince1970: 1_793_400_000)

        let elapsed = LyricsTiming.elapsed(
            songStart: now.addingTimeInterval(-150), heardClock: .behindLive(119), at: now
        ) ?? .nan

        XCTAssertEqual(LyricsTiming.currentLine(at: elapsed, in: song), 5, "sung")
        XCTAssertEqual(LyricsLead.shownLine(at: elapsed, in: song), 6, "shown, to read first")
        XCTAssertEqual(LyricsWindow.lines(around: 6, count: song.count), 5..<8)
    }

    // MARK: - Three lines: the one before, the one sung, the one after

    func test_the_sung_line_shows_between_the_one_before_and_the_one_after() {
        XCTAssertEqual(LyricsWindow.lines(around: 7, count: 20), 6..<9)
        XCTAssertEqual(LyricsWindow.middle(7, count: 20), 7)
    }

    /// Before the first line comes, the first two wait, the first where
    /// the sung one stands: no empty space.
    func test_before_the_first_line_the_first_two_wait_dimmed() {
        XCTAssertEqual(LyricsWindow.lines(around: nil, count: 20), 0..<2)
        XCTAssertEqual(LyricsWindow.middle(nil, count: 20), 0)
        XCTAssertEqual(LyricsWindow.opacity(of: 0, current: nil, count: 20), LyricsWindow.dim)
        XCTAssertEqual(LyricsWindow.opacity(of: 1, current: nil, count: 20), LyricsWindow.dim)
        XCTAssertEqual(LyricsWindow.opacity(of: 2, current: nil, count: 20), 0)
    }

    func test_the_first_and_the_last_lines_have_one_neighbour() {
        XCTAssertEqual(LyricsWindow.lines(around: 0, count: 20), 0..<2)
        XCTAssertEqual(LyricsWindow.lines(around: 19, count: 20), 18..<20)
        XCTAssertEqual(LyricsWindow.lines(around: 40, count: 20), 18..<20, "past the last line")
    }

    func test_empty_lyrics_show_nothing() {
        XCTAssertEqual(LyricsWindow.lines(around: 3, count: 0), 0..<0)
        XCTAssertEqual(LyricsWindow.lines(around: nil, count: 0), 0..<0)
    }

    /// The sung line is white, the ones beside it about half as bright,
    /// the others out of sight (the user: "just the colors to be a bit
    /// different for the active verse").
    func test_the_sung_line_is_white_and_its_neighbours_dimmed() {
        XCTAssertEqual(LyricsWindow.opacity(of: 7, current: 7, count: 20), 1)
        for index in [6, 8] {
            let opacity = LyricsWindow.opacity(of: index, current: 7, count: 20)
            XCTAssertGreaterThanOrEqual(opacity, 0.45)
            XCTAssertLessThanOrEqual(opacity, 0.55)
        }
        XCTAssertEqual(LyricsWindow.opacity(of: 5, current: 7, count: 20), 0)
        XCTAssertEqual(LyricsWindow.opacity(of: 9, current: 7, count: 20), 0)
    }

    // MARK: - One size, one column

    private let room = AmbientLyrics.width
    private let longLine = "Și voi locui în Casa Domnului până la sfârșitul zilelor mele. Amin"
    private let tooLong = String(repeating: "Aleluia, slavă Domnului în ceruri! ", count: 4)

    func test_the_size_reads_across_the_room() {
        XCTAssertGreaterThanOrEqual(LyricLineFit.size, 56)
        XCTAssertLessThanOrEqual(LyricLineFit.size, 72)
    }

    func test_short_lines_are_set_at_the_full_size() {
        XCTAssertEqual(LyricLineFit.songSize(for: ["Domnul este Păstorul meu:",
                                                   "nu voi duce lipsă de nimic."], room: room),
                       LyricLineFit.size)
    }

    /// A song with a line too long for one line is set smaller, all of it:
    /// every line at one size, and that line on one line.
    func test_a_long_line_sets_the_whole_song_smaller_and_stays_on_one_line() {
        XCTAssertGreaterThan(LyricLineFit.textWidth(longLine, size: LyricLineFit.size), room,
                             "too long at the full size")

        let column = LyricsColumn(texts: ["Domnul este Păstorul meu:", longLine], room: room)

        XCTAssertLessThan(column.size, LyricLineFit.size)
        XCTAssertGreaterThanOrEqual(column.size, LyricLineFit.minimumSize)
        XCTAssertEqual(column.rowHeights[0], column.rowHeights[1], "one line each, one size")
        XCTAssertEqual(LyricLineFit.lineCount(longLine, size: column.size, room: room), 1)
    }

    func test_a_line_too_long_even_at_the_minimum_takes_two_lines_not_less() {
        let column = LyricsColumn(texts: ["Amin", tooLong], room: room)

        XCTAssertEqual(column.size, LyricLineFit.minimumSize)
        XCTAssertEqual(column.rowHeights[1], 2 * column.rowHeights[0])
    }

    /// A line moving on scrolls the column up by exactly that line's
    /// height and the space after it: the next line takes its place.
    func test_a_line_moving_on_scrolls_the_column_by_its_height() {
        let column = LyricsColumn(texts: ["Unu", "Doi", tooLong, "Trei"], room: room)
        let slot = column.middleSlot

        let up = column.offset(showing: 1, at: slot) - column.offset(showing: 2, at: slot)
        let upPastTheLongOne = column.offset(showing: 2, at: slot) - column.offset(showing: 3, at: slot)

        XCTAssertEqual(up, column.rowHeights[1] + column.spacing)
        XCTAssertEqual(upPastTheLongOne, column.rowHeights[2] + column.spacing)
        XCTAssertEqual(column.offset(showing: 0, at: slot), slot, "the first line at the slot")
    }

    /// The window holds three lines of the largest size and the faded
    /// edges where lines come and go; the sung line stands in its middle.
    func test_the_window_holds_three_lines_and_the_sung_one_in_the_middle() {
        let column = LyricsColumn(texts: ["Unu", "Doi", "Trei"], room: room)
        let line = LyricLineFit.lineHeight(column.size)

        XCTAssertEqual(column.height, 3 * line + 2 * column.spacing + 2 * column.edge)
        XCTAssertEqual(column.middleSlot, column.edge + line + column.spacing)
        XCTAssertEqual(column.middleSlot + line / 2, column.height / 2, accuracy: 0.5)
    }

    /// A page's window holds its two lines and the one before and after
    /// it; the resting screen keeps room for it, the taller of the two.
    func test_a_pages_window_holds_four_lines_and_the_page_under_the_line_before() {
        let column = LyricsColumn(texts: ["Unu", "Doi", "Trei", "Patru"], room: room,
                                  rows: PlainLyricsPages.windowRows)
        let line = LyricLineFit.lineHeight(column.size)

        XCTAssertEqual(column.height, 4 * line + 3 * column.spacing + 2 * column.edge)
        XCTAssertEqual(column.middleSlot, column.edge + line + column.spacing)
        XCTAssertEqual(
            AmbientLyrics.height,
            LyricsColumn.height(for: LyricLineFit.size, rows: PlainLyricsPages.windowRows)
        )
        XCTAssertGreaterThan(AmbientLyrics.height, LyricsColumn.height(for: LyricLineFit.size))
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

    /// A page turning scrolls the column up by that page's lines, the
    /// same scroll as a timed line's.
    func test_a_page_turning_scrolls_the_column_up_by_the_page() {
        let pages = [["Unu", "Doi"], ["Trei"], ["Patru", "Cinci"]]
        let firstLines = PlainLyricsPages.firstLines(of: pages)
        let column = LyricsColumn(texts: pages.flatMap { $0 }, room: AmbientLyrics.width,
                                  rows: PlainLyricsPages.windowRows)
        let slot = column.middleSlot

        XCTAssertEqual(firstLines, [0, 2, 3])
        let up = column.offset(showing: firstLines[0], at: slot)
            - column.offset(showing: firstLines[1], at: slot)
        XCTAssertEqual(up, column.rowHeights[0] + column.rowHeights[1] + 2 * column.spacing)
    }

    /// "also display previous and next verse": the page bright, the line
    /// before it and the one after it dimmed, the others out of sight.
    func test_a_page_shows_between_the_line_before_and_the_one_after() {
        let page = 2..<4
        XCTAssertEqual(PlainLyricsPages.opacity(of: 2, page: page), 1)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 3, page: page), 1)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 1, page: page), LyricsWindow.dim)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 4, page: page), LyricsWindow.dim)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 0, page: page), 0)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 5, page: page), 0)
    }

    /// The first page has no line before it; a page of one line its next.
    func test_the_first_page_and_a_one_line_page_have_their_neighbours() {
        XCTAssertEqual(PlainLyricsPages.opacity(of: 0, page: 0..<2), 1)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 2, page: 0..<2), LyricsWindow.dim)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 3, page: 3..<4), 1)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 2, page: 3..<4), LyricsWindow.dim)
        XCTAssertEqual(PlainLyricsPages.opacity(of: 4, page: 3..<4), LyricsWindow.dim)
    }

    /// After the last page the first comes back with a fade, not a scroll
    /// all the way back: the round changes.
    func test_the_pages_count_their_rounds() {
        let every = PlainLyricsPages.interval

        XCTAssertEqual(PlainLyricsPages.round(at: every * 2.5, count: 3), 0)
        XCTAssertEqual(PlainLyricsPages.round(at: every * 3, count: 3), 1)
        XCTAssertEqual(PlainLyricsPages.round(at: .nan, count: 3), 0)
    }
}
