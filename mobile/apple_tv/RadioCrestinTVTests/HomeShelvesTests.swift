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
        XCTAssertEqual(HomeShelves.categoryNames(of: 2, in: shelves), ["Popular"])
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

    // MARK: - The hero's categories

    /// In the order of the rows: "Copii" stands over "Muzica".
    func test_the_hero_names_a_stations_first_two_categories() {
        let shelves = rows(
            favorites: [1],
            groups: [
                group(1, "general", order: 1, holding: [1, 2]),
                group(2, "muzica", order: 2, holding: [1, 3]),
                group(11, "copii", order: 9, holding: [1, 4]),
            ]
        )

        XCTAssertEqual(
            HomeShelves.categoryNames(of: 1, in: shelves),
            ["General", "Copii"]
        )
        XCTAssertEqual(HomeShelves.categoryNames(of: 4, in: shelves), ["Copii"])
        XCTAssertEqual(HomeShelves.categoryNames(of: 99, in: shelves), [])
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
        hasVideo: Bool = false
    ) -> StationPress {
        StationPress.action(
            showsFullScreen: showsFullScreen, isCurrent: isCurrent,
            wantsToPlay: wantsToPlay, hasVideo: hasVideo
        )
    }

    func test_a_station_plays_in_place_and_the_rows_stay() {
        for wantsToPlay in [false, true] {
            XCTAssertEqual(press(isCurrent: false, wantsToPlay: wantsToPlay), .tuneIn)
        }
    }

    func test_a_press_on_the_station_that_plays_lets_it_play() {
        XCTAssertEqual(press(isCurrent: true, wantsToPlay: true), .tuneIn)
    }

    func test_a_press_on_the_paused_station_plays_it_again() {
        XCTAssertEqual(press(isCurrent: true, wantsToPlay: false), .resume)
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

    /// TV and videos play in place and show alone at once: "directly when
    /// pressing on a video, open it".
    func test_a_video_that_plays_shows_alone() {
        XCTAssertEqual(
            press(isCurrent: true, wantsToPlay: true, hasVideo: true),
            .watch(resumes: false)
        )
    }

    func test_a_video_station_starts_and_shows_alone() {
        for wantsToPlay in [false, true] {
            XCTAssertEqual(
                press(isCurrent: false, wantsToPlay: wantsToPlay, hasVideo: true),
                .watch(resumes: false)
            )
        }
    }

    func test_a_paused_video_plays_again_and_shows_alone() {
        XCTAssertEqual(
            press(isCurrent: true, wantsToPlay: false, hasVideo: true),
            .watch(resumes: true)
        )
    }
}

/// Which stations start with a picture to watch.
final class StationVideoTests: XCTestCase {

    private func station(type: String, items: [String] = []) -> Station {
        Station(
            id: 1, slug: "s", title: "S", order: 0, thumbnailUrl: nil,
            totalListeners: nil, stationStreams: [], uptime: nil,
            nowPlaying: nil, reviewsStats: nil, stationType: type,
            playlistItems: items.enumerated().map { index, type in
                PlaylistItem(
                    id: index, order: index, type: type,
                    url: "https://example.com/\(index)", title: "\(index)",
                    thumbnailUrl: nil, durationSeconds: nil
                )
            },
            hlsDvrStreamUrl: nil
        )
    }

    func test_tv_starts_with_a_video() {
        XCTAssertTrue(station(type: "tv").startsWithVideo)
    }

    func test_a_radio_does_not() {
        XCTAssertFalse(station(type: "radio").startsWithVideo)
    }

    /// The player starts a playlist at its first playable item.
    func test_a_playlist_starts_with_its_first_playable_item() {
        XCTAssertTrue(station(type: "playlist", items: ["youtube", "video", "audio"]).startsWithVideo)
        XCTAssertFalse(station(type: "playlist", items: ["audio", "video"]).startsWithVideo)
        XCTAssertFalse(station(type: "playlist", items: ["youtube"]).startsWithVideo)
    }
}

/// What Back does on the home screen.
final class HomeBackTests: XCTestCase {

    func test_from_down_the_page_back_goes_to_its_top() {
        for hasVideo in [false, true] {
            XCTAssertEqual(HomeBack.action(isPastFirstRow: true, hasVideo: hasVideo), .toTop)
        }
    }

    func test_at_the_top_back_leaves_the_app() {
        XCTAssertEqual(HomeBack.action(isPastFirstRow: false, hasVideo: false), .leave)
    }

    /// "When pressing it two times, go directly in the video": twice from
    /// down the page, once from its top.
    func test_at_the_top_over_a_video_back_shows_the_video_alone() {
        XCTAssertEqual(HomeBack.action(isPastFirstRow: false, hasVideo: true), .watchVideo)
    }
}

/// Which of the top's controls takes the focus back after the screensaver.
final class HomeControlRestoreTests: XCTestCase {

    private func restored(
        _ last: HomeControl?,
        hasButtons: Bool = true,
        hasScrubber: Bool = false,
        hasLyrics: Bool = false
    ) -> HomeControl {
        HomeControl.restored(
            last, hasButtons: hasButtons,
            hasScrubber: hasScrubber, hasLyrics: hasLyrics
        )
    }

    func test_the_control_that_held_the_focus_takes_it_back() {
        let controls: [HomeControl] = [
            .previous, .play, .next, .like, .dislike,
            .list, .favorite, .share, .rest, .settings,
        ]
        for control in controls {
            XCTAssertEqual(restored(control), control)
        }
        XCTAssertEqual(restored(.scrubber, hasScrubber: true), .scrubber)
        XCTAssertEqual(restored(.lyrics, hasLyrics: true), .lyrics)
    }

    /// The playlist's item ended, or the next song has no lyrics.
    func test_a_control_gone_meanwhile_leaves_the_focus_to_play() {
        XCTAssertEqual(restored(.scrubber, hasScrubber: false), .play)
        XCTAssertEqual(restored(.lyrics, hasLyrics: false), .play)
    }

    /// The strips that only pass the focus on are never where it rests.
    func test_the_passing_strips_give_play() {
        XCTAssertEqual(restored(.bridge), .play)
        XCTAssertEqual(restored(.toCorner), .play)
        XCTAssertEqual(restored(nil), .play)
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
