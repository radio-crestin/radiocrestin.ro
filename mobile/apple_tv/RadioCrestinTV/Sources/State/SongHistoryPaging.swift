import Foundation

/// How far back "Melodii recente" has fetched a station's history, and the
/// older hour it fetches next as the listener moves down the list.
///
/// The API sends at most 24 hours a call, by default the last one, which
/// the first history of a station is. A range whose end is more than 60 s
/// old is final and cached by the CDN for every listener, so the older
/// ranges run between whole hours: two Apple TVs paging the same station
/// ask for the same URLs.
struct SongHistoryPaging: Equatable {
    static let hour: TimeInterval = 60 * 60
    /// Furthest back the list goes, from the station's first history.
    static let deepest: TimeInterval = 24 * hour
    /// Time without a song change after which the list stops: a station
    /// whose metadata stopped, or a long night programme.
    static let longestSilence: TimeInterval = 3 * hour
    /// A range ends at least this long ago, so it is final (the API caches
    /// those ending over 60 s ago) and no song can still be added to it.
    static let settling: TimeInterval = 2 * 60

    /// The earliest moment fetched: the songs that started before it are
    /// not known yet. The next range ends at it.
    private(set) var reach: Date
    /// Nothing older than this is asked for.
    let floor: Date
    /// The time fetched back to `reach` in which no song started.
    private(set) var silence: TimeInterval
    /// An older range is on its way; no second one is asked for meanwhile.
    private(set) var isLoading = false

    /// The paging after the first history, the last hour before `now`;
    /// `foundSongs` false when it held none.
    init(seededAt now: Date, foundSongs: Bool) {
        reach = now.addingTimeInterval(-Self.hour)
        floor = now.addingTimeInterval(-Self.deepest)
        silence = foundSongs ? 0 : Self.hour
    }

    /// Nothing more is fetched: 3 hours in a row brought no song, or the
    /// list reaches 24 hours back.
    var isExhausted: Bool {
        silence >= Self.longestSilence || reach <= floor
    }

    /// The range fetched next, or nil when the list is exhausted: from the
    /// whole hour before the one `reach` falls in, to the whole hour after
    /// `reach`. Once `reach` is on a whole hour, that is exactly the hour
    /// before it. The end stays `settling` before `now`, off the whole
    /// hour only when the first history began just after one.
    func nextRange(now: Date) -> DateInterval? {
        guard !isExhausted else { return nil }
        let start = Self.wholeHour(atOrBefore: reach).addingTimeInterval(-Self.hour)
        let end = min(
            Self.wholeHour(atOrAfter: reach),
            now.addingTimeInterval(-Self.settling)
        )
        guard end > start else { return nil }
        return DateInterval(start: start, end: end)
    }

    /// Starts fetching the next range: nil while one is on its way or
    /// when the list is exhausted.
    mutating func begin(now: Date) -> DateInterval? {
        guard !isLoading, let range = nextRange(now: now) else { return nil }
        isLoading = true
        return range
    }

    /// `range` arrived with `newPlays` songs the list did not have.
    mutating func finish(_ range: DateInterval, newPlays: Int) {
        isLoading = false
        let covered = max(0, reach.timeIntervalSince(range.start))
        reach = min(reach, range.start)
        silence = newPlays > 0 ? 0 : silence + covered
    }

    /// The fetch failed: the next move down asks for the same range again.
    mutating func fail() {
        isLoading = false
    }

    static func wholeHour(atOrBefore date: Date) -> Date {
        let seconds = date.timeIntervalSince1970
        return Date(timeIntervalSince1970: (seconds / hour).rounded(.down) * hour)
    }

    static func wholeHour(atOrAfter date: Date) -> Date {
        let seconds = date.timeIntervalSince1970
        return Date(timeIntervalSince1970: (seconds / hour).rounded(.up) * hour)
    }
}
