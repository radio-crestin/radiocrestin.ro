import XCTest
@testable import RadioCrestinTV

/// The playing screen's states: Banner, Rest, Verse, Video alone.
final class PlayerScreenStateTests: XCTestCase {

    private func state(
        isResting: Bool = true,
        showsVerse: Bool = false,
        hasVerse: Bool = true,
        hasCurrentStation: Bool = true,
        showsVideoAlone: Bool = false
    ) -> PlayerScreenState {
        .of(isResting: isResting, showsVerse: showsVerse, hasVerse: hasVerse,
            hasCurrentStation: hasCurrentStation, showsVideoAlone: showsVideoAlone)
    }

    func test_awake_it_is_the_banner_whatever_else_holds() {
        XCTAssertEqual(state(isResting: false, showsVerse: true, showsVideoAlone: true), .banner)
    }

    func test_resting_on_a_station_it_is_rest() {
        XCTAssertEqual(state(), .rest)
    }

    func test_once_the_verses_delay_is_up_it_is_the_verse() {
        XCTAssertEqual(state(showsVerse: true), .verse)
    }

    func test_without_a_station_it_rests_into_the_verse_at_once() {
        XCTAssertEqual(state(hasCurrentStation: false), .verse)
    }

    func test_without_a_verse_it_stays_on_rest() {
        XCTAssertEqual(state(showsVerse: true, hasVerse: false), .rest)
    }

    func test_a_video_that_plays_rests_alone_before_the_verse() {
        XCTAssertEqual(state(showsVerse: true, showsVideoAlone: true), .videoAlone)
    }

    func test_the_clock_shows_resting_and_the_band_with_a_station() {
        XCTAssertEqual([PlayerScreenState.banner, .rest, .verse, .videoAlone].map(\.showsClock),
                       [false, true, true, false])
        XCTAssertEqual([PlayerScreenState.banner, .rest, .verse, .videoAlone].map(\.showsBand),
                       [true, true, false, false])
    }
}

/// How the playing screen moves between its states.
final class PlayerScreenMotionTests: XCTestCase {

    func test_the_banner_fades_into_rest() {
        XCTAssertEqual(PlayerScreenMotion.resting(onPage: true), .fade(0.6))
    }

    func test_the_list_rests_as_a_cut() {
        XCTAssertEqual(PlayerScreenMotion.resting(onPage: false), .cut)
    }

    func test_a_press_on_rest_brings_the_buttons_back_softly() {
        XCTAssertEqual(PlayerScreenMotion.waking(from: .rest), .fade(0.3))
    }

    func test_a_press_on_the_verse_grows_its_pane_into_the_band() {
        XCTAssertEqual(PlayerScreenMotion.waking(from: .verse), .morph(0.8))
    }

    func test_only_a_cut_has_no_animation() {
        XCTAssertNil(PlayerScreenMotion.cut.animation)
        XCTAssertNotNil(PlayerScreenMotion.fade(0.6).animation)
        XCTAssertNotNil(PlayerScreenMotion.toVerse.animation)
    }
}

/// What the screen's model tells the page, the List and the timer.
@MainActor
final class PlayerScreenModelTests: XCTestCase {

    func test_resting_then_waking_from_the_verse_is_remembered_until_the_next_wake() {
        let model = PlayerScreenModel()
        model.rest(.resting)
        model.showVerse()
        model.showing(.verse)
        model.rest(.waking)

        XCTAssertFalse(model.isResting)
        XCTAssertFalse(model.showsVerse)
        XCTAssertTrue(model.isUp, "still over the List until it has gone")
        XCTAssertEqual(model.wokeFrom, .verse)

        model.rest(.gone)
        XCTAssertFalse(model.isUp)
    }

    func test_the_verse_comes_only_while_resting() {
        let model = PlayerScreenModel()
        model.showVerse()
        XCTAssertFalse(model.showsVerse)
    }
}

/// After previous / next the band leads with the new station for a few
/// seconds, then the song leads again.
@MainActor
final class StationAnnouncementTests: XCTestCase {

    func test_the_band_leads_with_the_station_from_the_press_then_hands_back() async {
        let announcement = StationAnnouncement()
        announcement.announce(7, for: .milliseconds(150))

        XCTAssertEqual(announcement.stationId, 7, "from the frame of the press")
        let handedBack = await eventually { announcement.stationId == nil }
        XCTAssertTrue(handedBack)
    }

    func test_each_press_of_a_run_starts_the_time_again() async {
        let announcement = StationAnnouncement()
        announcement.announce(7, for: .milliseconds(150))
        try? await Task.sleep(for: .milliseconds(100))
        announcement.announce(8, for: .milliseconds(300))
        try? await Task.sleep(for: .milliseconds(120))

        XCTAssertEqual(announcement.stationId, 8,
                       "the first press's end does not end the second's")
    }

    func test_it_lasts_as_a_tv_channel_banner() {
        XCTAssertEqual(StationAnnouncement.duration, .seconds(3))
    }
}

/// The station's row and place, which the band names after previous / next.
final class StationPlaceTests: XCTestCase {

    private func station(_ id: Int) -> Station {
        Station(
            id: id, slug: "s\(id)", title: "S\(id)", order: 0,
            thumbnailUrl: nil, totalListeners: nil,
            stationStreams: [StationStream(order: 0, type: "MP3", streamUrl: "https://x/s\(id).mp3")],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: nil, reviewsStats: nil, stationType: nil,
            playlistItems: nil, hlsDvrStreamUrl: nil
        )
    }

    private var shelves: [StationShelf] {
        [
            StationShelf(id: .favorites, title: "Favorite", stations: [station(1), station(2), station(3)]),
            StationShelf(id: .forYou, title: "Pentru tine", stations: [station(3), station(4)]),
        ]
    }

    func test_a_station_is_named_by_its_row_and_its_place_there() {
        XCTAssertEqual(shelves.place(of: 2), "Favorite · 2 din 3")
        XCTAssertEqual(shelves.place(of: 4), "Pentru tine · 2 din 2")
    }

    func test_a_station_in_two_rows_is_at_its_first_place_as_previous_next_walk_it() {
        XCTAssertEqual(shelves.place(of: 3), "Favorite · 3 din 3")
    }

    func test_a_station_no_row_shows_has_no_place() {
        XCTAssertNil(shelves.place(of: 9))
    }
}
