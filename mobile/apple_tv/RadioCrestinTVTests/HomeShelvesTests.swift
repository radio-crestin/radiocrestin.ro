import XCTest
@testable import RadioCrestinTV

/// Which rows the home screen shows, in what order, and what each holds.
final class HomeShelvesTests: XCTestCase {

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

    private func group(
        _ id: Int,
        _ slug: String,
        order: Int,
        holding stationIds: [Int]
    ) -> StationGroup {
        StationGroup(
            id: id,
            slug: slug,
            name: slug.capitalized,
            order: order,
            memberships: stationIds.map { .init(stationId: $0) }
        )
    }

    /// The rows of four stations shown as 1, 2, 3, 4.
    private func rows(
        favorites: [Int] = [],
        groups: [StationGroup]
    ) -> [StationShelf] {
        HomeShelves.build(
            all: [1, 2, 3, 4].map(station),
            favorites: favorites.map(station),
            groups: groups
        )
    }

    // MARK: - Order of the rows

    /// The favorites are the listener's one row: the stations played
    /// lately have none (the hero shows the last one at launch).
    func test_favorites_then_the_categories_with_copii_second() {
        let shelves = rows(
            favorites: [2],
            groups: [
                group(1, "general", order: 1, holding: [1, 2]),
                group(2, "muzica", order: 2, holding: [3]),
                group(11, "copii", order: 9, holding: [4]),
            ]
        )

        XCTAssertEqual(shelves.map(\.id), [
            .favorites, .group(1), .group(11), .group(2),
        ])
        XCTAssertEqual(shelves.map(\.title), [
            "Favorite", "General", "Copii", "Muzica",
        ])
    }

    /// The screen keeps the row mounted, without room, so the last
    /// favorite can leave it gracefully.
    func test_favorites_come_first_even_without_stations() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1, 2]),
            group(2, "muzica", order: 2, holding: [3, 4]),
        ])

        XCTAssertEqual(shelves.map(\.id), [.favorites, .group(1), .group(2)])
        XCTAssertEqual(shelves.first?.stations, [])
    }

    func test_the_categories_follow_their_order_then_the_apis_sequence() {
        let shelves = rows(groups: [
            group(5, "worship", order: 5, holding: [1, 4]),
            group(9, "emisiuni", order: 3, holding: [2]),
            group(3, "biblia", order: 3, holding: [3]),
        ])

        XCTAssertEqual(
            shelves.map(\.id),
            [.favorites, .group(9), .group(3), .group(5)]
        )
    }

    /// General, Copii, Popular, Muzica, Predici, then the others as the
    /// catalog orders them.
    func test_the_first_categories_stand_in_their_own_order() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1]),
            group(2, "muzica", order: 2, holding: [2]),
            group(9, "emisiuni", order: 3, holding: [2]),
            group(3, "popular", order: 3, holding: [3]),
            group(4, "predici", order: 4, holding: [4]),
            group(5, "worship", order: 5, holding: [1]),
            group(11, "copii", order: 9, holding: [4]),
        ])

        XCTAssertEqual(shelves.map(\.title), [
            "Favorite", "General", "Copii", "Popular", "Muzica", "Predici",
            "Emisiuni", "Worship",
        ])
    }

    /// A catalog without one of them, or with "Copii" ordered first.
    func test_the_first_categories_keep_their_order_when_some_are_missing() {
        let shelves = rows(groups: [
            group(11, "copii", order: 0, holding: [4]),
            group(5, "worship", order: 1, holding: [1]),
            group(4, "predici", order: 4, holding: [2]),
            group(1, "general", order: 6, holding: [1, 2, 3]),
        ])

        XCTAssertEqual(shelves.map(\.id), [
            .favorites, .group(1), .group(11), .group(4), .group(5),
        ])
    }

    // MARK: - "Pentru tine"

    /// After "Favorite", before "General", in its own order.
    func test_pentru_tine_stands_between_the_favorites_and_the_categories() {
        let shelves = HomeShelves.build(
            all: [1, 2, 3, 4].map(station),
            favorites: [station(2)],
            forYou: [3, 1, 4, 2].map(station),
            groups: [
                group(1, "general", order: 1, holding: [1, 2]),
                group(2, "muzica", order: 2, holding: [3, 4]),
            ]
        )

        XCTAssertEqual(shelves.map(\.id), [
            .favorites, .forYou, .group(1), .group(2),
        ])
        XCTAssertEqual(shelves[1].title, "Pentru tine")
        XCTAssertEqual(shelves[1].stations.map(\.id), [3, 1, 4, 2])
        XCTAssertFalse(shelves[1].isGrid)
    }

    /// Its stations are every station: the ones no category holds still
    /// have the last row.
    func test_pentru_tine_leaves_the_stations_without_a_category_their_row() {
        let shelves = HomeShelves.build(
            all: [1, 2, 3, 4].map(station),
            favorites: [],
            forYou: [4, 3, 2, 1].map(station),
            groups: [
                group(1, "general", order: 1, holding: [1, 2]),
                group(2, "muzica", order: 2, holding: [3]),
            ]
        )

        XCTAssertEqual(shelves.map(\.id), [
            .favorites, .forYou, .group(1), .group(2), .others,
        ])
        XCTAssertEqual(shelves.last?.stations.map(\.id), [4])
    }

    /// No row before the catalog has stations.
    func test_pentru_tine_without_stations_has_no_row() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1, 2]),
            group(2, "muzica", order: 2, holding: [3, 4]),
        ])

        XCTAssertFalse(shelves.contains { $0.id == .forYou })
    }

    // MARK: - Which categories show

    /// The API's "all" group: the other categories show its stations.
    func test_the_category_holding_every_grouped_station_is_left_out() {
        let shelves = rows(groups: [
            group(12, "radio", order: -1, holding: [1, 2, 3, 4]),
            group(1, "general", order: 1, holding: [1, 2]),
            group(2, "muzica", order: 2, holding: [3, 4]),
        ])

        XCTAssertEqual(
            shelves.map(\.id), [.favorites, .group(1), .group(2)]
        )
    }

    /// A category of stations the app does not have (private ones of
    /// another device, a station taken out of the catalog).
    func test_a_category_with_none_of_the_stations_is_left_out() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1, 3]),
            group(2, "muzica", order: 2, holding: [98, 99]),
            group(3, "popular", order: 3, holding: [2, 4]),
        ])

        XCTAssertEqual(
            shelves.map(\.id), [.favorites, .group(1), .group(3)]
        )
    }

    /// "Gospel" has no row. "International" shows its station too.
    func test_a_hidden_category_has_no_row() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1, 2]),
            group(6, "international", order: 6, holding: [3, 4]),
            group(7, "gospel", order: 7, holding: [3]),
        ])

        XCTAssertEqual(
            shelves.map(\.id), [.favorites, .group(1), .group(6)]
        )
    }

    /// Nowhere else on the screen, it would be lost with the row.
    func test_a_station_only_a_hidden_category_holds_joins_the_others() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1, 2]),
            group(7, "gospel", order: 7, holding: [3]),
        ])

        XCTAssertEqual(shelves.last?.id, .others)
        XCTAssertEqual(shelves.last?.stations.map(\.id), [3, 4])
    }

    /// "Biblia" has no row: its stations stand in "Predici", after
    /// that row's own.
    func test_a_merged_category_gives_its_stations_to_the_other_row() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1]),
            group(4, "predici", order: 4, holding: [3]),
            group(10, "biblia", order: 10, holding: [2, 4]),
        ])

        XCTAssertEqual(
            shelves.map(\.title), ["Favorite", "General", "Predici"]
        )
        XCTAssertEqual(shelves.last?.stations.map(\.id), [3, 2, 4])
    }

    /// A station of both stands once, among the row's own.
    func test_a_station_of_both_categories_keeps_its_own_place() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1]),
            group(4, "predici", order: 4, holding: [2, 4]),
            group(10, "biblia", order: 10, holding: [2, 3]),
        ])

        XCTAssertEqual(shelves.last?.stations.map(\.id), [2, 4, 3])
    }

    /// Without "Predici" in the catalog, its stations would be lost.
    func test_a_merged_category_keeps_its_row_without_the_other() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1, 3]),
            group(10, "biblia", order: 10, holding: [2, 4]),
        ])

        XCTAssertEqual(
            shelves.map(\.title), ["Favorite", "General", "Biblia"]
        )
    }

    // MARK: - Stations without a category

    /// The row of every station is gone: a station in no category but
    /// the API's "all" one would otherwise be nowhere on the screen.
    func test_stations_no_category_holds_have_the_last_row() {
        let shelves = rows(groups: [
            group(12, "radio", order: -1, holding: [1, 2, 3, 4]),
            group(1, "general", order: 1, holding: [2]),
            group(2, "muzica", order: 2, holding: [3]),
        ])

        XCTAssertEqual(
            shelves.map(\.id), [.favorites, .group(1), .group(2), .others]
        )
        XCTAssertEqual(shelves.last?.title, "Alte posturi")
        XCTAssertEqual(shelves.last?.stations.map(\.id), [1, 4])
    }

    /// A catalog saved before the categories, or an answer without them.
    func test_without_categories_one_row_holds_every_station() {
        let shelves = rows(groups: [])

        XCTAssertEqual(shelves.map(\.id), [.favorites, .others])
        XCTAssertEqual(shelves.last?.title, "Toate posturile")
        XCTAssertEqual(shelves.last?.stations.map(\.id), [1, 2, 3, 4])
    }

    // MARK: - The lines of the page

    private func shelf(_ id: StationShelf.ID, _ ids: [Int]) -> StationShelf {
        StationShelf(id: id, title: "\(id)", stations: ids.map(station))
    }

    /// A row scrolls sideways, however many stations it has.
    func test_a_row_is_one_line() {
        let general = shelf(.group(1), Array(1...20))

        let lines = HomeShelves.lines(of: [general], perLine: 7)

        XCTAssertEqual(lines.map(\.stations.count), [20])
        XCTAssertEqual(lines.first?.shown, general)
    }

    /// The stations without a category: line under line.
    func test_the_last_row_stands_in_a_grid() {
        let others = shelf(.others, Array(1...9))

        let lines = HomeShelves.lines(
            of: [shelf(.group(1), [1, 2]), others], perLine: 7
        )

        XCTAssertEqual(lines.map(\.id.shelf), [.group(1), .others, .others])
        XCTAssertEqual(lines.map(\.stations.count), [2, 7, 2])
        XCTAssertEqual(lines.last?.stations.map(\.id), [8, 9])
        XCTAssertEqual(lines.map(\.isFirst), [true, true, false])
    }

    /// Previous / next walk every station of the grid, not one line.
    func test_a_grids_line_knows_its_whole_row() {
        let others = shelf(.others, Array(1...9))

        let lines = HomeShelves.lines(of: [others], perLine: 7)

        XCTAssertEqual(lines.last?.shelf, others)
        XCTAssertEqual(lines.last?.shown.stations.map(\.id), [8, 9])
    }

    func test_a_grid_that_fits_one_line_is_one_line() {
        let lines = HomeShelves.lines(
            of: [shelf(.others, Array(1...7))], perLine: 7
        )

        XCTAssertEqual(lines.map(\.stations.count), [7])
    }

    /// "Favorite" without stations stays mounted, without room.
    func test_a_row_without_stations_is_one_empty_line() {
        let lines = HomeShelves.lines(
            of: [shelf(.favorites, [])], perLine: 7
        )

        XCTAssertEqual(lines.map(\.stations.count), [0])
    }

    // MARK: - What a row holds

    func test_a_category_row_keeps_the_order_the_stations_are_shown_in() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [4, 99, 2]),
            group(2, "muzica", order: 2, holding: [1, 3]),
        ])

        XCTAssertEqual(
            shelves.first { $0.id == .group(1) }?.stations.map(\.id), [2, 4]
        )
    }

    // MARK: - A category of its own ("Popular")

    /// "Popular" stood over "Muzica" with five of the same stations. Its
    /// stations stand in its row only; a row left without stations
    /// ("Emisiuni" here) goes.
    func test_the_stations_of_popular_stand_in_its_row_only() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1, 2]),
            group(2, "muzica", order: 2, holding: [2, 3, 4]),
            group(3, "popular", order: 3, holding: [2, 3]),
            group(9, "emisiuni", order: 3, holding: [2]),
        ])

        XCTAssertEqual(
            shelves.map(\.title), ["Favorite", "General", "Popular", "Muzica"]
        )
        XCTAssertEqual(
            shelves.map { $0.stations.map(\.id) }, [[], [1], [2, 3], [4]]
        )
    }

    /// A "Popular" with none of the app's stations takes none away.
    func test_popular_without_stations_leaves_the_other_rows_whole() {
        let shelves = rows(groups: [
            group(1, "general", order: 1, holding: [1]),
            group(2, "muzica", order: 2, holding: [2, 3]),
            group(3, "popular", order: 3, holding: [98]),
        ])

        XCTAssertEqual(
            shelves.map(\.title),
            ["Favorite", "General", "Muzica", "Alte posturi"]
        )
        XCTAssertEqual(
            shelves.first { $0.id == .group(2) }?.stations.map(\.id), [2, 3]
        )
    }
}

/// The home screen's sizes.
final class HomeLayoutTests: XCTestCase {

    /// "Copii", four stations: the room starts where a fifth card would
    /// stand and runs to the screen's edge.
    func test_a_row_that_ends_on_screen_leaves_room_after_its_last_card() {
        XCTAssertEqual(HomeLayout.roomAfter(cards: 4), 728)
        XCTAssertEqual(HomeLayout.roomAfter(cards: 1), 1562)
    }

    /// Six cards end before the screen's edge: the seventh card of the
    /// row above, cut by the edge, has none of them under it.
    func test_six_cards_still_leave_room() {
        XCTAssertEqual(HomeLayout.roomAfter(cards: 6), 172)
    }

    /// A line of the grid at the end of the page.
    func test_six_whole_cards_stand_side_by_side() {
        XCTAssertEqual(HomeLayout.cardsPerLine, 6)
    }

    /// The seventh card is cut by the screen's edge: every place a card
    /// shows at has a card.
    func test_a_row_that_goes_past_the_edge_leaves_no_room() {
        XCTAssertEqual(HomeLayout.roomAfter(cards: 7), 0)
        XCTAssertEqual(HomeLayout.roomAfter(cards: 70), 0)
    }
}

/// What a press on a station's card does.
final class StationPressTests: XCTestCase {

    private func press(
        showsFullScreen: Bool = false,
        isCurrent: Bool,
        wantsToPlay: Bool,
        showsVideo: Bool = false
    ) -> StationPress {
        StationPress.action(
            showsFullScreen: showsFullScreen, isCurrent: isCurrent,
            wantsToPlay: wantsToPlay, showsVideo: showsVideo
        )
    }

    func test_a_station_plays_in_place() {
        for wantsToPlay in [false, true] {
            for showsVideo in [false, true] {
                XCTAssertEqual(
                    press(isCurrent: false, wantsToPlay: wantsToPlay, showsVideo: showsVideo),
                    .tuneIn
                )
            }
        }
    }

    func test_a_press_on_the_radio_that_plays_lets_it_play() {
        XCTAssertEqual(press(isCurrent: true, wantsToPlay: true), .tuneIn)
    }

    func test_a_press_on_the_paused_station_plays_it_again() {
        for showsVideo in [false, true] {
            XCTAssertEqual(
                press(isCurrent: true, wantsToPlay: false, showsVideo: showsVideo),
                .resume
            )
        }
    }

    /// "Directly when pressing on a video, open it."
    func test_a_press_on_the_video_that_plays_shows_it_alone() {
        XCTAssertEqual(press(isCurrent: true, wantsToPlay: true, showsVideo: true), .watch)
    }

    /// YouTube clips open the full-screen player, which sends them to the
    /// YouTube app.
    func test_a_station_of_youtube_clips_opens_the_full_screen_player() {
        for isCurrent in [false, true] {
            XCTAssertEqual(
                press(showsFullScreen: true, isCurrent: isCurrent, wantsToPlay: false),
                .openPlayer
            )
        }
    }
}

/// What Back does on the home screen.
final class HomeBackTests: XCTestCase {

    func test_on_the_station_page_back_goes_to_the_list() {
        for isPastFirstRow in [false, true] {
            XCTAssertEqual(
                HomeBack.action(isStationPage: true, isPastFirstRow: isPastFirstRow),
                .toList
            )
        }
    }

    func test_on_the_list_back_goes_to_the_top_first() {
        XCTAssertEqual(HomeBack.action(isStationPage: false, isPastFirstRow: true), .toTop)
    }

    func test_at_the_top_of_the_list_back_leaves_the_app() {
        XCTAssertEqual(HomeBack.action(isStationPage: false, isPastFirstRow: false), .leave)
    }
}

/// How long the remote rests before the home screen's resting screen.
final class RestDelayTests: XCTestCase {

    func test_the_listeners_delay() {
        XCTAssertEqual(RestDelay.current(delay: 300, afterTuneIn: false), 300)
    }

    /// "reduce the display of the screensaver to be faster at 3s", for a
    /// radio as for a video.
    func test_three_seconds_after_a_tune_in_or_on_the_player() {
        XCTAssertEqual(RestDelay.current(delay: 300, afterTuneIn: true), 3)
        XCTAssertEqual(RestDelay.current(delay: 300, afterTuneIn: false, onPlayer: true), 3)
    }

    func test_a_shorter_delay_stays() {
        XCTAssertEqual(RestDelay.current(delay: 2, afterTuneIn: true), 2)
    }

    /// The screensaver turned off ("Oprit") stays off.
    func test_never_when_turned_off() {
        XCTAssertEqual(RestDelay.current(delay: 0, afterTuneIn: true), 0)
    }
}

/// Which of the top's controls takes the focus back after the screensaver.
final class HomeControlRestoreTests: XCTestCase {

    private func restored(
        _ last: HomeControl?,
        hasButtons: Bool = true,
        hasScrubber: Bool = false,
        hasPlaylist: Bool = false
    ) -> HomeControl {
        HomeControl.restored(
            last, hasButtons: hasButtons,
            hasScrubber: hasScrubber, hasPlaylist: hasPlaylist
        )
    }

    func test_the_control_that_held_the_focus_takes_it_back() {
        let controls: [HomeControl] = [
            .previous, .play, .next, .like, .dislike,
            .back, .favorite, .rest, .settings,
        ]
        for control in controls {
            XCTAssertEqual(restored(control), control)
        }
        // A row of Settings' menu: Settings, the menu opening again.
        for row: HomeControl in [.list, .share, .subtitles, .lyrics, .fireplace, .fireplaceSound,
                                 .sleep, .allSettings] {
            XCTAssertEqual(restored(row), .settings)
        }
        XCTAssertEqual(restored(.scrubber, hasScrubber: true), .scrubber)
        XCTAssertEqual(restored(.playlist, hasPlaylist: true), .playlist)
    }

    /// The playlist's item ended.
    func test_a_control_gone_meanwhile_leaves_the_focus_to_play() {
        XCTAssertEqual(restored(.scrubber, hasScrubber: false), .play)
        XCTAssertEqual(restored(.playlist, hasPlaylist: false), .play)
    }

    /// "move the subtitles in the quick settings": a row of the menu,
    /// "Dezactivate" while none show.
    func test_subtitles_are_a_menu_row_named_for_what_shows() {
        XCTAssertTrue(HomeControl.subtitles.isInMenu)
        XCTAssertEqual(SubtitlesMenuRow.detail(nil), "Dezactivate")
        XCTAssertEqual(SubtitlesMenuRow.detail("Engleză"), "Engleză")
    }

    func test_nothing_held_gives_play() {
        XCTAssertEqual(restored(nil), .play)
    }

    /// "when going up, focus on toate posturile button": Up from the page
    /// lands on it, whichever corner button tvOS found; moves along the top
    /// line stay where they go.
    func test_up_from_the_page_lands_on_all_stations() {
        XCTAssertTrue(HomeControl.upLandsOnAllStations(from: .play, to: .list))
        XCTAssertTrue(HomeControl.upLandsOnAllStations(from: .scrubber, to: .settings))
        XCTAssertFalse(HomeControl.upLandsOnAllStations(from: .play, to: .back))
        XCTAssertFalse(HomeControl.upLandsOnAllStations(from: .back, to: .list))
        XCTAssertFalse(HomeControl.upLandsOnAllStations(from: nil, to: .favorite))
    }

    func test_without_buttons_settings_takes_it() {
        XCTAssertEqual(restored(.play, hasButtons: false), .settings)
    }
}

/// The hero's lines about the station it shows, and its buttons' words.
final class HomeHeroTextTests: XCTestCase {

    /// A station starts from the home screen: until its sound comes, the
    /// line says the press was taken.
    func test_the_status_says_the_station_is_connecting() {
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .radio, playback: .playing,
                isConnecting: true, isFavorite: false
            ),
            "SE CONECTEAZĂ"
        )
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .radio, playback: .paused,
                isConnecting: true, isFavorite: false
            ),
            "ÎN PAUZĂ"
        )
    }

    /// The card's hint for VoiceOver.
    func test_a_press_is_named_by_what_it_does() {
        XCTAssertEqual(HomeHeroText.press(kind: .radio, playback: .notCurrent), "Apasă pentru a asculta")
        XCTAssertEqual(HomeHeroText.press(kind: .radio, playback: .playing), "Se redă")
        XCTAssertEqual(HomeHeroText.press(kind: .radio, playback: .paused), "Apasă pentru a relua")
        XCTAssertEqual(HomeHeroText.press(kind: .tv, playback: .notCurrent), "Apasă pentru a reda")
    }

    func test_the_play_button_says_what_it_does_to_a_radio() {
        let titles = [StationCard.Playback.notCurrent, .playing, .paused]
            .map { HomeHeroText.playButton(kind: .radio, playback: $0) }
        let pauses = [StationCard.Playback.notCurrent, .playing, .paused]
            .map { HomeHeroText.playButtonPauses(kind: .radio, playback: $0) }

        XCTAssertEqual(titles, ["Ascultă", "Pauză", "Reia"])
        XCTAssertEqual(pauses, [false, true, false])
    }

    /// Every station plays on the main screen: the button plays and
    /// pauses a TV or a playlist too.
    func test_the_play_button_plays_and_pauses_tv_and_playlists() {
        for kind in [StationKind.tv, .playlist] {
            XCTAssertEqual(HomeHeroText.playButton(kind: kind, playback: .notCurrent), "Redă")
            XCTAssertTrue(HomeHeroText.playButtonPauses(kind: kind, playback: .playing))
        }
    }

    func test_the_status_says_whether_the_station_plays_here() {
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .radio, playback: .notCurrent, isFavorite: false
            ),
            "ÎN DIRECT"
        )
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .radio, playback: .playing, isFavorite: false
            ),
            "SE AUDE ACUM"
        )
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .radio, playback: .paused, isFavorite: false
            ),
            "ÎN PAUZĂ"
        )
    }

    func test_the_status_names_tv_and_playlist_stations() {
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .tv, playback: .notCurrent, isFavorite: false
            ),
            "TV ÎN DIRECT"
        )
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .playlist, playback: .notCurrent, isFavorite: false
            ),
            "LISTĂ DE REDARE"
        )
    }

    /// After a launch nothing plays: the line tells why the hero shows
    /// this station.
    func test_the_status_names_the_station_played_last() {
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .radio, playback: .notCurrent,
                wasHeardLast: true, isFavorite: true
            ),
            "ASCULTAT ULTIMA DATĂ · POST FAVORIT"
        )
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .playlist, playback: .notCurrent,
                wasHeardLast: true, isFavorite: false
            ),
            "ASCULTAT ULTIMA DATĂ"
        )
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .tv, playback: .notCurrent,
                wasHeardLast: true, isFavorite: false
            ),
            "VĂZUT ULTIMA DATĂ"
        )
    }

    func test_the_status_marks_a_favorite() {
        XCTAssertEqual(
            HomeHeroText.status(
                kind: .radio, playback: .playing, isFavorite: true
            ),
            "SE AUDE ACUM · POST FAVORIT"
        )
    }

    func test_the_details_count_the_listeners_then_name_the_categories() {
        XCTAssertEqual(
            HomeHeroText.details(
                listeners: 52, categories: ["General", "Muzica"]
            ),
            "52 de ascultători acum · General · Muzica"
        )
        XCTAssertEqual(
            HomeHeroText.details(listeners: 1, categories: []),
            "1 ascultător acum"
        )
    }

    /// A station that reports no listeners shows no count of zero.
    func test_the_details_leave_out_a_missing_listener_count() {
        XCTAssertEqual(
            HomeHeroText.details(listeners: nil, categories: ["Copii"]),
            "Copii"
        )
        XCTAssertEqual(
            HomeHeroText.details(listeners: 0, categories: ["Copii"]),
            "Copii"
        )
        XCTAssertEqual(HomeHeroText.details(listeners: 0, categories: []), "")
    }

    func test_a_radio_is_on_air_with_its_song_and_artist() throws {
        let playing = try station(song: #"{"id":1,"name":"Psalmul 23","artist":{"id":2,"name":"Corul Speranța"}}"#)
        let unnamedArtist = try station(song: #"{"id":1,"name":"Psalmul 23"}"#)
        let silent = try station(song: nil)

        XCTAssertEqual(HomeHeroText.onAir(playing), "Psalmul 23 · Corul Speranța")
        XCTAssertEqual(HomeHeroText.onAir(unnamedArtist), "Psalmul 23")
        XCTAssertEqual(HomeHeroText.onAir(silent), "")
    }

    func test_a_tv_station_is_on_air_with_its_own_label() throws {
        let tv = try station(song: nil, type: "tv")

        XCTAssertEqual(HomeHeroText.onAir(tv), "Transmisiune live")
    }

    /// A station as the API sends it, playing `song` (a `song` object).
    private func station(song: String?, type: String = "radio") throws -> Station {
        let nowPlaying = song.map { #"{"id":1,"timestamp":null,"song":\#($0)}"# }
            ?? "null"
        let json = """
        {
          "id": 1, "slug": "s1", "title": "S1", "order": 0,
          "station_streams": [], "station_type": "\(type)",
          "now_playing": \(nowPlaying)
        }
        """
        return try JSONDecoder().decode(Station.self, from: Data(json.utf8))
    }
}

/// The catalog's categories, as the API sends them next to the stations.
final class StationCatalogTests: XCTestCase {

    private let stations = """
    [{ "id": 7, "slug": "s7", "title": "S7", "order": 0, "station_streams": [] }]
    """

    func test_the_catalog_decodes_its_categories() throws {
        let json = """
        {
          "__typename": "queryRoot",
          "stations": \(stations),
          "station_groups": [
            {
              "__typename": "StationGroupType",
              "id": 11, "name": "Copii", "order": 9, "slug": "copii",
              "station_to_station_groups": [
                { "__typename": "StationToStationGroupType", "station_id": 7, "order": 0 },
                { "__typename": "StationToStationGroupType", "station_id": 9, "order": 3 }
              ]
            }
          ]
        }
        """

        let catalog = try JSONDecoder().decode(
            StationCatalog.self, from: Data(json.utf8)
        )

        XCTAssertEqual(catalog.stations.map(\.id), [7])
        XCTAssertEqual(catalog.groups.map(\.name), ["Copii"])
        XCTAssertEqual(catalog.groups.first?.slug, "copii")
        XCTAssertEqual(catalog.groups.first?.order, 9)
        XCTAssertEqual(catalog.groups.first?.stationIds, [7, 9])
    }

    /// The private-station endpoint answers without categories.
    func test_a_catalog_without_categories_decodes() throws {
        let json = #"{ "stations": \#(stations) }"#

        let catalog = try JSONDecoder().decode(
            StationCatalog.self, from: Data(json.utf8)
        )

        XCTAssertEqual(catalog.stations.map(\.id), [7])
        XCTAssertEqual(catalog.groups, [])
    }

    /// Categories in a shape the app does not know cost the home screen
    /// their rows, never the stations.
    func test_categories_that_do_not_decode_leave_the_stations() throws {
        let json = #"{ "stations": \#(stations), "station_groups": [{ "id": "x" }] }"#

        let catalog = try JSONDecoder().decode(
            StationCatalog.self, from: Data(json.utf8)
        )

        XCTAssertEqual(catalog.stations.map(\.id), [7])
        XCTAssertEqual(catalog.groups, [])
    }
}

/// The station page is the playing screen with its buttons in the band at
/// the bottom: the buttons in the row the band keeps under its lines, a
/// playlist's scrubber over them, its line where the artist's is.
final class BandLayoutTests: XCTestCase {

    private var bottom: CGFloat { AmbientLayout.screenHeight - AmbientLayout.bottomInset }

    func test_the_buttons_stand_on_the_bands_lower_edge() {
        XCTAssertEqual(HomeLayout.heroControlsTop + AmbientLayout.controlsHeight, bottom)
    }

    func test_the_buttons_start_where_the_lines_do() {
        XCTAssertEqual(HomeLayout.heroTextLeading,
                       AmbientLayout.sideInset + AmbientLayout.artworkSide + AmbientLayout.artworkGap)
    }

    func test_the_lines_end_where_the_buttons_room_begins() {
        let artistBottom = AmbientLayout.artistTop(hasScrubber: false) + AmbientLayout.artistHeight
        XCTAssertEqual(artistBottom + AmbientLayout.controlsGap, HomeLayout.heroControlsTop)
    }

    func test_a_playlists_scrubber_stands_between_its_line_and_its_buttons() {
        let lineBottom = HomeLayout.heroSubtitleTop + AmbientLayout.artistHeight
        XCTAssertLessThanOrEqual(lineBottom, HomeLayout.scrubberTop)
        XCTAssertLessThan(HomeLayout.scrubberTop + HomeLayout.scrubberHeight, HomeLayout.heroControlsTop)
    }

    func test_the_picture_is_as_tall_as_a_radios_lines_and_buttons() {
        XCTAssertEqual(AmbientLayout.artworkSide,
                       bottom - AmbientLayout.artistTop(hasScrubber: false)
                       + AmbientLayout.textHeight - AmbientLayout.artistHeight, accuracy: 0.5)
    }
}

/// What stands beside a station's name on the playing screens (the user:
/// "while the video or audio streaming is loading, display a loading
/// indicator near the station title").
final class PlaybackSignTests: XCTestCase {

    func test_a_spinner_while_it_loads() {
        XCTAssertEqual(PlaybackSign.shown(isConnecting: true, wantsToPlay: true, canPlay: true),
                       .loading)
    }

    func test_nothing_while_it_plays() {
        XCTAssertEqual(PlaybackSign.shown(isConnecting: false, wantsToPlay: true, canPlay: true),
                       .none)
    }

    func test_paused_while_paused() {
        XCTAssertEqual(PlaybackSign.shown(isConnecting: false, wantsToPlay: false, canPlay: true),
                       .paused)
    }

    /// A playlist of YouTube clips never played: it is not paused.
    func test_nothing_for_a_station_that_cant_play_here() {
        XCTAssertEqual(PlaybackSign.shown(isConnecting: false, wantsToPlay: false, canPlay: false),
                       .none)
    }
}

/// The station page's title line (the user: "when it's not displayed,
/// display nothing"): the station's name, large, stands over it.
final class HomeHeroTitleTests: XCTestCase {

    private func radio(song: String?) -> Station {
        Station(
            id: 1, slug: "s1", title: "Radio Unu", order: 1,
            thumbnailUrl: nil, totalListeners: 3,
            stationStreams: [StationStream(order: 0, type: "HLS", streamUrl: "https://x/s.m3u8")],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: song.map {
                NowPlaying(id: 1, timestamp: "2026-12-11T14:00:00+00:00",
                           song: Song(id: 1, name: $0, thumbnailUrl: nil, artist: nil))
            },
            reviewsStats: nil, stationType: nil, playlistItems: nil, hlsDvrStreamUrl: nil
        )
    }

    func test_the_song_on_air() {
        XCTAssertEqual(HomeHeroText.title(radio(song: "Psalmul 23")), "Psalmul 23")
    }

    func test_nothing_without_a_song_not_the_stations_name_again() {
        XCTAssertEqual(HomeHeroText.title(radio(song: nil)), "")
    }
}

/// What the home screen rests into over a video: the video alone only once
/// it shows a picture, never a black screen.
final class VideoRestTests: XCTestCase {

    private func rests(_ state: AudioPlayer.PlaybackState, isVideo: Bool = true,
                       hasPlayed: Bool = false) -> Bool {
        VideoRest.showsVideoAlone(isVideo: isVideo, state: state, hasPlayed: hasPlayed)
    }

    func test_a_loading_video_rests_as_its_station() {
        XCTAssertFalse(rests(.connecting("TV")))
    }

    func test_a_channel_that_never_starts_rests_as_its_station() {
        XCTAssertFalse(rests(.failed("Nu s-a putut conecta la post")))
    }

    func test_a_playing_video_rests_alone() {
        XCTAssertTrue(rests(.playing("TV")))
    }

    func test_a_paused_video_rests_as_its_paused_station() {
        XCTAssertFalse(rests(.paused("TV"), hasPlayed: true))
    }

    func test_a_stall_after_it_played_keeps_the_video() {
        XCTAssertTrue(rests(.connecting("TV"), hasPlayed: true))
    }

    func test_a_radio_never_rests_as_a_video() {
        XCTAssertFalse(rests(.playing("Radio"), isVideo: false, hasPlayed: true))
    }
}

/// When the home screen rests: soon after a pause on the player too.
final class HomeRestTests: XCTestCase {

    private func plan(playing: Bool = false, paused: Bool = false,
                      screensaver: TimeInterval = 300, verse: TimeInterval = 60)
        -> (delay: TimeInterval, soonOnPlayer: Bool) {
        HomeRest.plan(isPlaying: playing, isPaused: paused,
                      screensaverDelay: screensaver, verseDelay: verse)
    }

    func test_playing_rests_after_the_screensaver_delay_and_soon_on_the_player() {
        let rest = plan(playing: true)
        XCTAssertEqual(rest.delay, 300)
        XCTAssertTrue(rest.soonOnPlayer)
    }

    func test_paused_rests_soon_on_the_player_too() {
        let rest = plan(paused: true)
        XCTAssertTrue(rest.soonOnPlayer)
        XCTAssertEqual(RestDelay.current(delay: rest.delay, afterTuneIn: false, onPlayer: true), 3)
    }

    func test_paused_elsewhere_rests_no_later_than_the_verse_comes() {
        XCTAssertEqual(plan(paused: true).delay, 60)
        XCTAssertEqual(plan(paused: true, screensaver: 30).delay, 30)
    }

    func test_paused_with_the_verse_off_still_rests() {
        XCTAssertEqual(plan(paused: true, verse: 0).delay, 300)
    }

    func test_paused_with_the_screensaver_off_waits_for_the_verse() {
        let rest = plan(paused: true, screensaver: 0)
        XCTAssertEqual(rest.delay, 60)
        XCTAssertFalse(rest.soonOnPlayer)
    }

    func test_nothing_tuned_in_waits_for_the_verse() {
        let rest = plan()
        XCTAssertEqual(rest.delay, 60)
        XCTAssertFalse(rest.soonOnPlayer)
    }
}

/// The loading skeleton over the song's lines: nothing for a quick load, a
/// soft rise, then a gentle breath.
final class LoadingSkeletonTests: XCTestCase {

    private let start = Date(timeIntervalSinceReferenceDate: 1000)

    private func opacity(after seconds: TimeInterval, appears: Bool = false) -> Double {
        LoadingSkeleton.opacity(at: start.addingTimeInterval(seconds), since: start, appears: appears)
    }

    func test_a_load_under_a_second_shows_nothing() {
        XCTAssertLessThan(LoadingSkeleton.grace, .seconds(1))
        XCTAssertEqual(LoadingSkeleton.opacity(at: start, since: nil, appears: false), 1)
        XCTAssertEqual(LoadingSkeleton.opacity(at: start, since: nil, appears: true), 0)
    }

    func test_it_rises_from_nothing() {
        XCTAssertEqual(opacity(after: 0), 1)
        XCTAssertEqual(opacity(after: 0, appears: true), 0)
        XCTAssertGreaterThan(opacity(after: 0.3), opacity(after: 0.6))
    }

    func test_the_lines_breathe_but_stay_readable() {
        // One and a half breaths in, at full strength: the dimmest.
        XCTAssertEqual(opacity(after: LoadingSkeleton.period * 1.5), 0.45, accuracy: 0.001)
        XCTAssertEqual(opacity(after: LoadingSkeleton.period * 2), 0.8, accuracy: 0.001)
    }

    func test_a_blank_lines_bar_breathes_too() {
        XCTAssertEqual(opacity(after: LoadingSkeleton.period * 1.5, appears: true), 0.55, accuracy: 0.001)
        XCTAssertEqual(opacity(after: LoadingSkeleton.period * 2, appears: true), 1, accuracy: 0.001)
    }
}
