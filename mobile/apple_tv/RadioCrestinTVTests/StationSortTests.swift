import XCTest
@testable import RadioCrestinTV

final class StationSortTests: XCTestCase {

    private func station(
        slug: String,
        title: String,
        listeners: Int? = 0,
        avgRating: Double = 0,
        reviewCount: Int = 0,
        id: Int? = nil
    ) -> Station {
        Station(
            id: id ?? abs(slug.hashValue),
            slug: slug,
            title: title,
            order: 0,
            thumbnailUrl: nil,
            totalListeners: listeners,
            stationStreams: [
                StationStream(order: 0, type: "MP3",
                              streamUrl: "https://x/\(slug)"),
            ],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: nil,
            reviewsStats: ReviewsStats(
                averageRating: avgRating,
                numberOfReviews: reviewCount
            ),
            stationType: nil,
            playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }

    // MARK: - Alphabetical

    func test_alphabetical_uses_locale_insensitive_compare() {
        let stations = [
            station(slug: "z", title: "Zenith"),
            station(slug: "a", title: "Älska"),
            station(slug: "b", title: "Beta"),
        ]
        let sorted = StationSortService.sort(
            stations, by: .alphabetical,
            playCounts: [:], favoriteSlugs: []
        )
        XCTAssertEqual(sorted.map(\.title), ["Älska", "Beta", "Zenith"])
    }

    func test_alphabetical_is_case_insensitive() {
        let stations = [
            station(slug: "x", title: "alpha"),
            station(slug: "y", title: "Beta"),
            station(slug: "z", title: "GAMMA"),
        ]
        let sorted = StationSortService.sort(
            stations, by: .alphabetical,
            playCounts: [:], favoriteSlugs: []
        )
        XCTAssertEqual(sorted.map(\.title), ["alpha", "Beta", "GAMMA"])
    }

    // MARK: - Listeners

    func test_listeners_sort_descending_with_nil_treated_as_zero() {
        let stations = [
            station(slug: "a", title: "A", listeners: 5),
            station(slug: "b", title: "B", listeners: nil),
            station(slug: "c", title: "C", listeners: 100),
            station(slug: "d", title: "D", listeners: 20),
        ]
        let sorted = StationSortService.sort(
            stations, by: .listeners,
            playCounts: [:], favoriteSlugs: []
        )
        XCTAssertEqual(sorted.map(\.slug), ["c", "d", "a", "b"])
    }

    // MARK: - Most played

    func test_mostPlayed_orders_by_play_count_desc() {
        let stations = [
            station(slug: "a", title: "A", listeners: 10, avgRating: 5,
                    reviewCount: 1),
            station(slug: "b", title: "B", listeners: 1),
            station(slug: "c", title: "C", listeners: 1),
        ]
        let sorted = StationSortService.sort(
            stations, by: .mostPlayed,
            playCounts: ["b": 10, "c": 5, "a": 1],
            favoriteSlugs: []
        )
        XCTAssertEqual(sorted.map(\.slug), ["b", "c", "a"])
    }

    func test_mostPlayed_breaks_ties_by_score_when_no_plays() {
        let stations = [
            station(slug: "a", title: "A", listeners: 0,
                    avgRating: 1, reviewCount: 1),  // low score
            station(slug: "b", title: "B", listeners: 100,
                    avgRating: 5, reviewCount: 10), // high score
        ]
        // Equal play counts → tie-break by score (b wins).
        let sorted = StationSortService.sort(
            stations, by: .mostPlayed,
            playCounts: [:],
            favoriteSlugs: []
        )
        XCTAssertEqual(sorted.first?.slug, "b")
    }

    // MARK: - Recommended

    func test_recommended_returns_empty_for_empty_input() {
        let sorted = StationSortService.sort(
            [], by: .recommended,
            playCounts: [:], favoriteSlugs: []
        )
        XCTAssertEqual(sorted.count, 0)
    }

    func test_recommended_starts_with_station_of_the_day() {
        let stations = [
            station(slug: "alpha", title: "Alpha", listeners: 1),
            station(slug: "bravo", title: "Bravo", listeners: 2),
            station(slug: "charlie", title: "Charlie", listeners: 3),
        ]
        let sorted = StationSortService.sort(
            stations, by: .recommended,
            playCounts: [:], favoriteSlugs: []
        )
        // Whatever station-of-day is, it must be first.
        XCTAssertEqual(sorted.count, stations.count)
        let stationOfDay = sorted.first!.slug
        XCTAssertTrue(["alpha", "bravo", "charlie"].contains(stationOfDay))
    }

    // MARK: - Recommended, as the phone orders it

    /// Ten stations "a" to "j", "a" with the most listeners, "j" with the
    /// fewest, so the score order is a, b, c… j.
    private var tenStations: [Station] {
        "abcdefghij".enumerated().map { index, letter in
            station(slug: String(letter), title: String(letter).uppercased(),
                    listeners: 100 - index * 10)
        }
    }

    private func bucharest(
        _ month: Int, _ day: Int, _ hour: Int, _ minute: Int = 0
    ) -> Date {
        var components = DateComponents(
            year: 2026, month: month, day: day, hour: hour, minute: minute
        )
        components.timeZone = TimeZone(identifier: "Europe/Bucharest")
        return Calendar(identifier: .gregorian).date(from: components)!
    }

    private var bucharestCalendar: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Bucharest")!
        return calendar
    }

    /// Jan 3 at noon in Bucharest: day 3, so of the ten sorted by slug,
    /// "d" is the station of the day, wherever the tests run.
    private func forYou(
        plays: [String: Int],
        favorites: Set<String>
    ) -> [String] {
        StationSortService.sort(
            tenStations, by: .recommended,
            playCounts: plays, favoriteSlugs: favorites,
            now: bucharest(1, 3, 12)
        ).map(\.slug)
    }

    /// The phone's `_sortRecommended`: the station of the day, the five
    /// played most without the favorites and the station of the day
    /// (equal counts by score), topped up by score, then the rest by
    /// score with the favorites among them.
    func test_recommended_pins_the_five_most_played_after_the_station_of_the_day() {
        let order = forYou(
            plays: ["g": 9, "b": 7, "e": 7, "c": 20, "d": 50, "j": 2],
            favorites: ["c"]
        )

        XCTAssertEqual(order, ["d", "g", "b", "e", "j", "a", "c", "f", "h", "i"])
    }

    /// A new install: nothing played, the five best scored after the
    /// station of the day, the favorites left for the rest.
    func test_recommended_without_plays_pins_the_best_scored() {
        XCTAssertEqual(
            forYou(plays: [:], favorites: ["c"]),
            ["d", "a", "b", "e", "f", "g", "c", "h", "i", "j"]
        )
        XCTAssertEqual(
            forYou(plays: [:], favorites: []),
            ["d", "a", "b", "c", "e", "f", "g", "h", "i", "j"]
        )
    }

    /// Plays of stations the catalog no longer lists take no place.
    func test_recommended_ignores_plays_of_stations_that_left() {
        XCTAssertEqual(
            forYou(plays: ["gone": 99, "i": 1], favorites: []),
            ["d", "i", "a", "b", "c", "e", "f", "g", "h", "j"]
        )
    }

    func test_recommended_keeps_every_station_once() {
        let order = forYou(plays: ["d": 3, "a": 1], favorites: ["a", "d"])

        XCTAssertEqual(order.count, 10)
        XCTAssertEqual(Set(order).count, 10)
    }

    // MARK: - Station of the day

    /// Days counted as the phone counts them: Jan 1 is day 1, and in
    /// summer time the day turns at 1:00, the elapsed hours being one
    /// fewer.
    func test_the_day_of_the_year_is_the_phones() {
        func day(_ date: Date) -> Int {
            StationSortService.dayOfYear(of: date, calendar: bucharestCalendar)
        }
        XCTAssertEqual(day(bucharest(1, 1, 0, 30)), 1)
        XCTAssertEqual(day(bucharest(1, 3, 12)), 3)
        XCTAssertEqual(day(bucharest(4, 1, 0, 30)), 90)
        XCTAssertEqual(day(bucharest(4, 1, 12)), 91)
    }

    func test_the_station_of_the_day_rotates_by_slug() {
        let slugs = (1...4).map { day in
            StationSortService.stationOfTheDaySlug(
                tenStations, now: bucharest(1, day, 12),
                calendar: bucharestCalendar
            )
        }

        XCTAssertEqual(slugs, ["b", "c", "d", "e"])
    }

    // MARK: - Private stations pinned first

    func test_private_stations_pin_first_in_alphabetical() {
        let stations = [
            station(slug: "a", title: "Alpha", id: 1),
            station(slug: "z", title: "Zulu (privat)", id: 100),
            station(slug: "b", title: "Beta", id: 2),
            station(slug: "m", title: "Mike (privat)", id: 101),
        ]
        let sorted = StationSortService.sort(
            stations, by: .alphabetical,
            playCounts: [:], favoriteSlugs: [],
            privateIds: [100, 101]
        )
        // Private block first (alphabetical among themselves), then the
        // public stations alphabetically.
        XCTAssertEqual(sorted.map(\.id), [101, 100, 1, 2])
    }

    func test_private_stations_pin_first_in_listeners_sort() {
        let stations = [
            station(slug: "pub-big", title: "P", listeners: 500, id: 1),
            station(slug: "priv-small", title: "S", listeners: 1, id: 100),
        ]
        let sorted = StationSortService.sort(
            stations, by: .listeners,
            playCounts: [:], favoriteSlugs: [],
            privateIds: [100]
        )
        // Even with far fewer listeners, the private station pins first.
        XCTAssertEqual(sorted.map(\.id), [100, 1])
    }

    func test_no_private_ids_leaves_order_unchanged() {
        let stations = [
            station(slug: "b", title: "Beta"),
            station(slug: "a", title: "Alpha"),
        ]
        let withDefault = StationSortService.sort(
            stations, by: .alphabetical,
            playCounts: [:], favoriteSlugs: []
        )
        let withEmpty = StationSortService.sort(
            stations, by: .alphabetical,
            playCounts: [:], favoriteSlugs: [],
            privateIds: []
        )
        XCTAssertEqual(withDefault.map(\.slug), withEmpty.map(\.slug))
    }

    // MARK: - Score snapshot

    func test_scoreSnapshot_normalizes_against_max() {
        let stations = [
            station(slug: "a", title: "A", listeners: 10,
                    avgRating: 4, reviewCount: 5), // reviewScore=20
            station(slug: "b", title: "B", listeners: 100,
                    avgRating: 5, reviewCount: 10), // reviewScore=50
        ]
        let snap = StationSortService.scoreSnapshot(for: stations)
        // b has the max review and listener count → score should be 1.0.
        XCTAssertEqual(snap["b"]?.score ?? 0, 1.0, accuracy: 0.001)
        // a is half listeners (10/100) and 0.4 of reviews (20/50)
        // → (0.4 * 0.5) + (0.1 * 0.5) = 0.25.
        XCTAssertEqual(snap["a"]?.score ?? 0, 0.25, accuracy: 0.001)
    }

    func test_scoreSnapshot_returns_empty_for_empty_input() {
        let snap = StationSortService.scoreSnapshot(for: [])
        XCTAssertTrue(snap.isEmpty)
    }
}

// MARK: - Play counts

/// A pick counts as a play once its audio has run 30 s without stopping
/// (here 50 ms), as on the phone.
@MainActor
final class PlayCountTrackerTests: XCTestCase {
    private var counted: [String] = []

    private func tracker() -> PlayCountTracker {
        PlayCountTracker(threshold: .milliseconds(50)) { [weak self] slug in
            self?.counted.append(slug)
        }
    }

    private func wait() async throws {
        try await Task.sleep(for: .milliseconds(200))
    }

    func test_a_station_played_long_enough_counts_once() async throws {
        let tracker = tracker()
        tracker.stationPicked("a")
        tracker.playingChanged(true)
        try await wait()
        tracker.playingChanged(false)
        tracker.playingChanged(true)
        try await wait()

        XCTAssertEqual(counted, ["a"])
    }

    func test_a_station_stopped_before_the_threshold_does_not_count() async throws {
        let tracker = tracker()
        tracker.stationPicked("a")
        tracker.playingChanged(true)
        tracker.playingChanged(false)
        try await wait()

        XCTAssertEqual(counted, [])
    }

    /// Passing through "a" on the way to "b".
    func test_a_station_skipped_over_does_not_count() async throws {
        let tracker = tracker()
        tracker.stationPicked("a")
        tracker.playingChanged(true)
        tracker.stationPicked("b")
        tracker.playingChanged(false)
        tracker.playingChanged(true)
        try await wait()

        XCTAssertEqual(counted, ["b"])
    }

    func test_nothing_counts_without_a_pick() async throws {
        let tracker = tracker()
        tracker.playingChanged(true)
        try await wait()

        XCTAssertEqual(counted, [])
    }
}
