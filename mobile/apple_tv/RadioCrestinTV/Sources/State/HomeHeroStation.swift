import Foundation

/// The station the top of the home screen shows, and why that one.
///
/// It is the station that plays, not the one in focus. It followed the
/// focus at first, as a preview of the card under it. Once it had play
/// buttons of its own, and a press played a station where the listener
/// was, the top read as the player: one that turned to another station
/// at every move of the remote no longer told what was heard, and its
/// buttons acted on a station other than the one playing.
struct HomeHeroStation: Equatable {
    enum Reason: Equatable {
        /// It plays, or is paused.
        case current
        /// Nothing plays since the launch: the station played last, the
        /// one the remote's Play button starts too
        /// (`PlaybackCoordinator.togglePlayback`).
        case heardLast
        /// Nothing was played yet: the first station on screen.
        case first
    }

    let station: Station
    let reason: Reason

    /// - Parameters:
    ///   - current: the station that plays or is paused, if any.
    ///   - heardLast: the station played last, if the catalog lists it.
    ///   - shelves: the rows as shown.
    static func pick(
        current: Station?,
        heardLast: Station?,
        shelves: [StationShelf]
    ) -> HomeHeroStation? {
        if let current {
            return HomeHeroStation(station: current, reason: .current)
        }
        if let heardLast {
            return HomeHeroStation(station: heardLast, reason: .heardLast)
        }
        let first = shelves.first { !$0.stations.isEmpty }?.stations.first
        return first.map { HomeHeroStation(station: $0, reason: .first) }
    }
}
