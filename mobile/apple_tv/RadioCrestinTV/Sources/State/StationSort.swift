import Foundation

/// Sort strategies that can be applied to the station list.
/// Mirrors `lib/services/station_sort_service.dart` so the same four
/// "Pentru tine / Cele mai ascultate / După ascultători / Alfabetic"
/// labels render across phone, Android TV, and Apple TV.
enum StationSort: String, CaseIterable, Identifiable {
    case recommended
    case mostPlayed
    case listeners
    case alphabetical

    var id: String { rawValue }

    /// The order until the listener picks one: PostHog's
    /// `default-station-sort`, the phone's flag, else "Pentru tine". Its
    /// `rating` variant, an order the Apple TV lacks, leaves "Pentru tine".
    static let flagDefault = SettingDefault(flagKey: "default-station-sort", builtIn: StationSort.recommended)

    var label: String {
        switch self {
        case .recommended: return "Pentru tine"
        case .mostPlayed:  return "Cele mai ascultate"
        case .listeners:   return "După numărul de ascultători"
        case .alphabetical: return "Alfabetic"
        }
    }

    var systemIcon: String {
        switch self {
        case .recommended:  return "sparkles"
        case .mostPlayed:   return "music.note"
        case .listeners:    return "person.2"
        case .alphabetical: return "textformat.abc"
        }
    }
}

/// Pure sort helpers. Inputs are the station list + per-user signals
/// (play counts, favorites). Output is a deterministic ordering.
enum StationSortService {
    /// Sorts the station list. Stations whose id is in `privateIds`
    /// (device-allowlisted private stations) are pinned FIRST in every
    /// sort mode — sorted among themselves by the same criteria — with
    /// the sorted public stations following.
    ///
    /// - Parameter now: the moment the station of the day is picked for
    ///   ("Pentru tine").
    static func sort(
        _ stations: [Station],
        by option: StationSort,
        playCounts: [String: Int],
        favoriteSlugs: Set<String>,
        privateIds: Set<Int> = [],
        now: Date = Date()
    ) -> [Station] {
        func sorted(_ part: [Station]) -> [Station] {
            sortCore(part, by: option, playCounts: playCounts,
                     favoriteSlugs: favoriteSlugs, now: now)
        }
        guard !privateIds.isEmpty else { return sorted(stations) }
        return sorted(stations.filter { privateIds.contains($0.id) })
            + sorted(stations.filter { !privateIds.contains($0.id) })
    }

    /// Applies one sort strategy to a homogeneous partition.
    private static func sortCore(
        _ stations: [Station],
        by option: StationSort,
        playCounts: [String: Int],
        favoriteSlugs: Set<String>,
        now: Date
    ) -> [Station] {
        let scores = scoreSnapshot(for: stations)
        switch option {
        case .recommended:
            return recommended(stations,
                               playCounts: playCounts,
                               favorites: favoriteSlugs,
                               scores: scores,
                               now: now)
        case .mostPlayed:
            return mostPlayed(stations, playCounts: playCounts, scores: scores)
        case .listeners:
            return stations.sorted {
                ($0.totalListeners ?? 0) > ($1.totalListeners ?? 0)
            }
        case .alphabetical:
            return stations.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }
        }
    }

    // MARK: - Recommended ("Pentru tine")

    /// How many of the listener's most played stations "Pentru tine" pins
    /// after the station of the day, as the phone (`mostPlayedPinned` in
    /// `station_sort_service.dart`) and the website do.
    static let mostPlayedPinned = 5

    /// The phone's "Pentru tine" (`_sortRecommended`):
    /// 1. the station of the day (a daily rotation, by slug);
    /// 2. the `mostPlayedPinned` stations played most, without the
    ///    favorites, topped up by score while fewer were played (a new
    ///    install has none);
    /// 3. every other station by score (50% reviews + 50% listeners),
    ///    the favorites among them.
    ///
    /// Equal play counts go by score, then by slug: the phone keeps the
    /// order they were first played in, which tvOS does not save.
    private static func recommended(
        _ stations: [Station],
        playCounts: [String: Int],
        favorites: Set<String>,
        scores: [String: StationScore],
        now: Date
    ) -> [Station] {
        guard !stations.isEmpty else { return [] }

        let bySlug = Dictionary(
            stations.map { ($0.slug, $0) },
            uniquingKeysWith: { first, _ in first }
        )

        let stationOfDay = stationOfTheDaySlug(stations, now: now)
        var placed: Set<String> = stationOfDay.map { [$0] } ?? []

        func score(_ slug: String) -> Double { scores[slug]?.score ?? 0 }
        var pinned = playCounts
            .filter { bySlug[$0.key] != nil
                && $0.value > 0
                && !placed.contains($0.key)
                && !favorites.contains($0.key) }
            .sorted { a, b in
                if a.value != b.value { return a.value > b.value }
                if score(a.key) != score(b.key) {
                    return score(a.key) > score(b.key)
                }
                return a.key < b.key
            }
            .prefix(mostPlayedPinned)
            .map(\.key)

        if pinned.count < mostPlayedPinned {
            let alreadyPlaced = placed.union(pinned)
            let candidates = stations
                .filter { !alreadyPlaced.contains($0.slug)
                    && !favorites.contains($0.slug) }
            for s in sortByScore(candidates, scores: scores) {
                if pinned.count >= mostPlayedPinned { break }
                pinned.append(s.slug)
            }
        }
        placed.formUnion(pinned)

        let remaining = sortByScore(
            stations.filter { !placed.contains($0.slug) },
            scores: scores
        )

        var result: [Station] = []
        if let sod = stationOfDay, let s = bySlug[sod] {
            result.append(s)
        }
        result.append(contentsOf: pinned.compactMap { bySlug[$0] })
        result.append(contentsOf: remaining)
        return result
    }

    // MARK: - Most played

    private static func mostPlayed(
        _ stations: [Station],
        playCounts: [String: Int],
        scores: [String: StationScore]
    ) -> [Station] {
        return stations.sorted { a, b in
            let pa = playCounts[a.slug] ?? 0
            let pb = playCounts[b.slug] ?? 0
            if pa != pb { return pa > pb }
            // Tie-break by score so stations with no plays at all still
            // get a sensible secondary order rather than random.
            return (scores[a.slug]?.score ?? 0) > (scores[b.slug]?.score ?? 0)
        }
    }

    // MARK: - Score snapshot (50% reviews + 50% listeners, normalized)

    struct StationScore: Equatable {
        let score: Double
        let listeners: Int
        let rating: Double
    }

    static func scoreSnapshot(for stations: [Station]) -> [String: StationScore] {
        guard !stations.isEmpty else { return [:] }
        let maxReviewRaw = stations.map(\.reviewScore).max() ?? 0
        let maxListenersRaw = Double(stations.map { $0.totalListeners ?? 0 }.max() ?? 0)
        let maxReview = max(maxReviewRaw, 1)
        let maxListeners = max(maxListenersRaw, 1)

        var snapshot: [String: StationScore] = [:]
        for s in stations {
            let listeners = Double(s.totalListeners ?? 0)
            let reviewScore = s.reviewScore
            snapshot[s.slug] = StationScore(
                score: (reviewScore / maxReview) * 0.5
                    + (listeners / maxListeners) * 0.5,
                listeners: s.totalListeners ?? 0,
                rating: reviewScore
            )
        }
        return snapshot
    }

    private static func sortByScore(
        _ stations: [Station],
        scores: [String: StationScore]
    ) -> [Station] {
        return stations.sorted {
            (scores[$0.slug]?.score ?? 0) > (scores[$1.slug]?.score ?? 0)
        }
    }

    /// Station of the day — deterministic daily rotation through the
    /// stations sorted by slug, as the phone and the website pick it.
    static func stationOfTheDaySlug(
        _ stations: [Station],
        now: Date = Date(),
        calendar: Calendar = Calendar(identifier: .gregorian)
    ) -> String? {
        guard !stations.isEmpty else { return nil }
        let stable = stations.sorted { $0.slug < $1.slug }
        let index = dayOfYear(of: now, calendar: calendar) % stable.count
        return stable[index].slug
    }

    /// Whole days since midnight of Dec 31 before `date`'s year, so Jan 1
    /// is day 1. Counted in elapsed hours as the phone's
    /// `now.difference(DateTime(year, 1, 0)).inDays` is: after a change
    /// to summer time the day starts an hour later.
    static func dayOfYear(of date: Date, calendar: Calendar) -> Int {
        let year = calendar.component(.year, from: date)
        guard let start = calendar.date(
            from: DateComponents(year: year, month: 1, day: 0)
        ) else { return 0 }
        return max(Int(date.timeIntervalSince(start) / 86_400), 0)
    }
}

// MARK: - Play counts

/// Counts a picked station as played once its audio has run for
/// `threshold` without stopping, as the phone's `PlayCountTracker`
/// (`play_count_service.dart`) does.
///
/// Passing through stations (previous / next, a tune-in paused right
/// away) is not listening: counting it would pin to "Pentru tine" the
/// stations the listener only skipped over.
@MainActor
final class PlayCountTracker {
    let threshold: Duration
    private let onCounted: @MainActor (String) -> Void
    private var pendingSlug: String?
    private var timer: Task<Void, Never>?

    init(
        threshold: Duration = .seconds(30),
        onCounted: @escaping @MainActor (String) -> Void
    ) {
        self.threshold = threshold
        self.onCounted = onCounted
    }

    /// `slug` was picked; it counts once it has played for `threshold`.
    func stationPicked(_ slug: String) {
        cancelTimer()
        pendingSlug = slug
    }

    /// The picked station's audio started or stopped playing.
    func playingChanged(_ playing: Bool) {
        guard playing else {
            cancelTimer()
            return
        }
        guard let slug = pendingSlug, timer == nil else { return }
        timer = Task { [weak self, threshold] in
            try? await Task.sleep(for: threshold)
            guard !Task.isCancelled, let self else { return }
            self.timer = nil
            self.pendingSlug = nil
            self.onCounted(slug)
        }
    }

    private func cancelTimer() {
        timer?.cancel()
        timer = nil
    }
}

// MARK: - Stable on-screen order

/// The order of a station list as the listener saw it.
///
/// Rankings move by themselves: every play bumps a play count and every
/// metadata tick changes the listener numbers behind the score. Sorting
/// again on each change slid cards around under the focus, and made
/// "Postul următor" walk a list that reordered itself after every step
/// (Eldad → Gosen → Suceava → Gosen → Eldad). The UI keeps the order it
/// showed and ranks again only at natural boundaries
/// (`AppState.refreshOrder(of:)`); station values keep updating by id.
struct StationOrder: Equatable {
    /// Station ids, the first one shown first.
    let ids: [Int]

    init(ids: [Int]) {
        self.ids = ids
    }

    init(_ stations: [Station]) {
        self.ids = stations.map(\.id)
    }

    /// `members` laid out in this order. Ids no longer among `members`
    /// are dropped; members this order has not seen yet (a new station,
    /// a new favorite) go at the end in their own order, so no card
    /// already on screen moves.
    func arrange(_ members: [Station]) -> [Station] {
        var byId: [Int: Station] = [:]
        for station in members where byId[station.id] == nil {
            byId[station.id] = station
        }
        var placed: Set<Int> = []
        var result: [Station] = []
        result.reserveCapacity(byId.count)
        for id in ids {
            guard let station = byId[id], placed.insert(id).inserted
            else { continue }
            result.append(station)
        }
        for station in members where placed.insert(station.id).inserted {
            result.append(station)
        }
        return result
    }

    /// The id `step` places away from `currentId` in `ids`, wrapping
    /// around both ends. A station that is not in `ids` enters the list
    /// at its first id going forward and at its last going back. Nil
    /// when there is no other station to go to.
    static func neighbor(of currentId: Int, step: Int, in ids: [Int]) -> Int? {
        guard !ids.isEmpty, step != 0 else { return nil }
        guard let index = ids.firstIndex(of: currentId) else {
            return step > 0 ? ids.first : ids.last
        }
        let count = ids.count
        let target = ids[((index + step) % count + count) % count]
        return target == currentId ? nil : target
    }

    /// Where previous / next go: the neighbour in `browsing` (the row the
    /// station was opened from) when it holds the station and another one
    /// to go to, otherwise the neighbour in `fallback` ("Pentru tine" as
    /// shown). A station opened from a one-card "Favorite" thus still
    /// steps somewhere instead of leaving the buttons dead. The fallback is
    /// worked out only then: it rebuilds the home screen's rows.
    static func neighbor(
        of currentId: Int,
        step: Int,
        in browsing: [Int],
        orElseIn fallback: @autoclosure () -> [Int]
    ) -> Int? {
        if browsing.contains(currentId),
           let id = neighbor(of: currentId, step: step, in: browsing) {
            return id
        }
        return neighbor(of: currentId, step: step, in: fallback())
    }

    /// The card that takes focus back when Now Playing closes: the one
    /// that was opened, or — when it left the list meanwhile (e.g. it
    /// was removed from Favorite) — the card now in its place. Nil for
    /// an empty list.
    static func focusTarget(
        openedId: Int,
        openedIndex: Int,
        in ids: [Int]
    ) -> Int? {
        if ids.contains(openedId) { return openedId }
        guard !ids.isEmpty else { return nil }
        return ids[min(max(openedIndex, 0), ids.count - 1)]
    }
}
