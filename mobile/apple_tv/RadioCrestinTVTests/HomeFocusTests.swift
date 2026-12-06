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

/// What is drawn over the page leaves the screen with it.
@MainActor
final class MovesWithPageTests: XCTestCase {

    func test_the_buttons_show_whole_with_the_page_at_its_top() {
        XCTAssertEqual(MovesWithPage.opacity(pageTop: 0), 1)
        XCTAssertEqual(MovesWithPage.opacity(pageTop: -200), 1)
    }

    /// Gone once their top passes the screen's top: their lower edge
    /// would otherwise show along it.
    func test_the_buttons_are_gone_once_their_top_leaves_the_screen() {
        XCTAssertEqual(
            MovesWithPage.opacity(pageTop: -HomeLayout.heroControlsTop), 0
        )
        XCTAssertEqual(MovesWithPage.opacity(pageTop: -3000), 0)
    }

    func test_the_buttons_fade_as_they_reach_the_screens_top() {
        let opacity = MovesWithPage.opacity(
            pageTop: -HomeLayout.heroControlsTop + 40
        )

        XCTAssertEqual(opacity, 0.5, accuracy: 0.001)
    }
}
