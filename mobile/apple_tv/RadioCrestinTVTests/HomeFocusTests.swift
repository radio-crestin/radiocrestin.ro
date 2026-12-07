import XCTest
@testable import RadioCrestinTV

/// Which station the top of the home screen shows.
final class HomeHeroStationTests: XCTestCase {

    private func station(_ id: Int) -> Station {
        Station(
            id: id,
            slug: "s\(id)",
            title: "S\(id)",
            order: 0,
            thumbnailUrl: nil,
            totalListeners: nil,
            stationStreams: [],
            uptime: nil,
            nowPlaying: nil,
            reviewsStats: nil,
            stationType: nil,
            playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }

    private func shelf(_ id: StationShelf.ID, _ ids: [Int]) -> StationShelf {
        StationShelf(id: id, title: "\(id)", stations: ids.map(station))
    }

    /// "Favorite" without stations takes no room on the screen.
    private var shelves: [StationShelf] {
        [
            shelf(.favorites, []),
            shelf(.group(1), [1, 2]),
            shelf(.group(2), [2, 3, 4]),
        ]
    }

    /// Whatever card holds focus, and whichever station played before.
    func test_the_hero_shows_the_station_that_plays() {
        let hero = HomeHeroStation.pick(
            current: station(3), heardLast: station(2), shelves: shelves
        )

        XCTAssertEqual(hero?.station.id, 3)
        XCTAssertEqual(hero?.reason, .current)
    }

    /// The station the remote's Play button starts.
    func test_after_a_launch_the_hero_shows_the_station_played_last() {
        let hero = HomeHeroStation.pick(
            current: nil, heardLast: station(4), shelves: shelves
        )

        XCTAssertEqual(hero?.station.id, 4)
        XCTAssertEqual(hero?.reason, .heardLast)
    }

    func test_before_any_play_the_hero_shows_the_first_card() {
        let hero = HomeHeroStation.pick(
            current: nil, heardLast: nil, shelves: shelves
        )

        XCTAssertEqual(hero?.station.id, 1)
        XCTAssertEqual(hero?.reason, .first)
    }

    func test_without_stations_there_is_nothing_to_show() {
        XCTAssertNil(HomeHeroStation.pick(
            current: nil, heardLast: nil, shelves: [shelf(.favorites, [])]
        ))
    }
}

/// Where focus goes back to among the cards, and when the top's buttons
/// come within its reach.
@MainActor
final class HomeFocusTests: XCTestCase {

    /// The launch's focus is the first card's: the buttons would take it.
    func test_the_buttons_wait_for_a_card_to_take_focus() {
        let focus = HomeFocus()
        XCTAssertFalse(focus.hasReachedCard)

        focus.cardTookFocus(stationId: 1, in: .group(1))

        XCTAssertTrue(focus.hasReachedCard)
    }

    func test_focus_goes_back_to_the_last_card_of_each_row() {
        let focus = HomeFocus()
        focus.cardTookFocus(stationId: 2, in: .group(1))
        focus.cardTookFocus(stationId: 4, in: .group(2))
        focus.cardTookFocus(stationId: 3, in: .group(2))

        XCTAssertEqual(focus.lastCard, [.group(1): 2, .group(2): 3])
    }

    /// The buttons hold focus: the way back to the cards stays.
    func test_the_buttons_taking_focus_keep_the_way_back() {
        let focus = HomeFocus()
        focus.cardTookFocus(stationId: 2, in: .group(2))

        focus.controlsTookFocus()

        XCTAssertFalse(focus.isOnCard)
        XCTAssertEqual(focus.lastCard[.group(2)], 2)
    }

    func test_a_card_taking_focus_ends_the_controls_hold_on_it() {
        let focus = HomeFocus()
        focus.controlsTookFocus()
        XCTAssertFalse(focus.isOnCard)

        focus.cardTookFocus(stationId: 1, in: .group(1))

        XCTAssertTrue(focus.isOnCard)
    }
}

/// Whether the page stands at its top, where the hero's buttons and
/// Settings show.
@MainActor
final class HomeTopTests: XCTestCase {

    private func top(firstRow: StationShelf.ID = .group(1)) -> HomeTop {
        let top = HomeTop()
        top.firstRow(is: firstRow)
        return top
    }

    func test_the_page_starts_at_its_top() {
        XCTAssertFalse(top().isPastFirstRow)
    }

    func test_focus_in_the_first_row_keeps_the_page_at_its_top() {
        let top = top()

        top.cardTookFocus(in: .group(1))

        XCTAssertFalse(top.isPastFirstRow)
    }

    func test_focus_in_a_row_under_the_first_scrolls_the_top_away() {
        let top = top()

        top.cardTookFocus(in: .group(2))

        XCTAssertTrue(top.isPastFirstRow)
    }

    func test_coming_back_to_the_first_row_brings_the_top_back() {
        let top = top()
        top.cardTookFocus(in: .group(2))

        top.cardTookFocus(in: .group(1))

        XCTAssertFalse(top.isPastFirstRow)
    }

    /// The first favorite comes in over the row in focus, which is the
    /// second row from then on.
    func test_a_row_coming_in_over_the_focused_one_scrolls_the_top_away() {
        let top = top()
        top.cardTookFocus(in: .group(1))

        top.firstRow(is: .favorites)

        XCTAssertTrue(top.isPastFirstRow)
    }

    /// The hero's favorite button made the first favorite: the new row
    /// shows under the hero, and the buttons stay.
    func test_the_first_row_changing_under_the_controls_keeps_the_top() {
        let top = top()
        top.cardTookFocus(in: .group(1))
        top.controlsTookFocus()

        top.firstRow(is: .favorites)

        XCTAssertFalse(top.isPastFirstRow)
    }

    /// Menu asked for the top and no card took the focus: the next Menu
    /// is the system's, and leaves the app.
    func test_giving_up_going_back_frees_menu() {
        let top = top()
        top.cardTookFocus(in: .group(2))

        top.gaveUpGoingBack()

        XCTAssertFalse(top.isPastFirstRow)
    }
}

/// The player stays in its place and fades back as the page scrolls.
@MainActor
final class StaysBehindPageTests: XCTestCase {

    func test_the_player_shows_whole_with_the_page_at_its_top() {
        XCTAssertEqual(StaysBehindPage.fading(pageTop: 0), 0)
    }

    func test_the_player_fades_as_the_rows_come_up() {
        let fading = StaysBehindPage.fading(pageTop: -HomeLayout.restingRowsDrop / 2)
        XCTAssertEqual(fading, 0.5, accuracy: 0.001)
    }

    func test_the_player_is_gone_with_the_first_row_in_focus() {
        XCTAssertEqual(StaysBehindPage.fading(pageTop: -HomeLayout.restingRowsDrop), 1)
    }

    func test_the_player_is_gone_further_down() {
        XCTAssertEqual(StaysBehindPage.fading(pageTop: -3000), 1)
    }
}

@MainActor
final class HomeScrollRestTests: XCTestCase {
    private let first = ShelfLine.ID(shelf: .favorites, index: 0)
    private let lower = ShelfLine.ID(shelf: .others, index: 2)

    func test_with_no_line_played_from_the_page_rests_at_its_top() {
        XCTAssertEqual(HomeScroll().restTop(for: nil), 0)
    }

    func test_the_first_line_rests_with_the_page_at_its_top() {
        let scroll = HomeScroll()
        scroll.lineTops[first] = HomeLayout.heroHeight
        XCTAssertEqual(scroll.restTop(for: first), 0)
    }

    func test_a_lower_line_rests_where_the_first_one_does() {
        let scroll = HomeScroll()
        scroll.lineTops[lower] = HomeLayout.heroHeight + 1200
        XCTAssertEqual(scroll.restTop(for: lower), -1200)
    }

    func test_a_line_not_measured_yet_rests_with_the_page_at_its_top() {
        XCTAssertEqual(HomeScroll().restTop(for: lower), 0)
    }
}

@MainActor
final class HomeFocusRestingLineTests: XCTestCase {

    func test_a_line_over_the_resting_one_hides_the_player() {
        let focus = HomeFocus()
        focus.lineTookFocus(isAboveRestingLine: true)
        XCTAssertTrue(focus.isAboveRestingLine)
    }

    func test_back_on_the_player_it_shows_again() {
        let focus = HomeFocus()
        focus.lineTookFocus(isAboveRestingLine: true)
        focus.controlsTookFocus()
        XCTAssertFalse(focus.isAboveRestingLine)
    }
}
