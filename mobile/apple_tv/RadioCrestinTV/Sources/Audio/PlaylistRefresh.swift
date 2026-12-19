import Foundation

/// How often the live playlist sync fetches the current playlist station's
/// items again (`/station-playlist`), so items added or removed in the
/// admin show without reopening it.
///
/// * The station sets `playlist_refresh_seconds`: at that cadence while it
///   is the current station, its page open or not.
/// * It does not: every 5 s while its page is open, and not otherwise, as
///   before the field existed.
enum PlaylistRefresh {
    /// The cadence without a station setting, and the shortest one: the
    /// endpoint caches its answer for 5-second windows.
    static let defaultInterval: TimeInterval = 5

    /// Seconds between two fetches; nil when none should run.
    static func interval(
        for station: Station?,
        pageIsOpen: Bool
    ) -> TimeInterval? {
        guard let station, station.kind == .playlist else { return nil }
        if let seconds = station.playlistRefreshSeconds, seconds > 0 {
            return max(TimeInterval(seconds), defaultInterval)
        }
        return pageIsOpen ? defaultInterval : nil
    }
}
