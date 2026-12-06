import Foundation

/// What a press on a station's card does on the home screen.
enum StationPress: Equatable {
    /// Plays the station. The listener stays on the home screen.
    case tuneIn
    /// The station is the current one, paused or stopped: it plays again.
    case resume
    /// Opens Now Playing.
    case openPlayer

    /// The app is one screen: the player on top, the stations under it.
    /// A press plays the station and leaves the listener in the rows, as
    /// the user asked ("when selecting a station, keep the list open");
    /// the station that plays again goes on, a paused one plays again.
    /// A station with a picture to watch (TV, a playlist of videos,
    /// YouTube clips to open) opens the full-screen player.
    ///
    /// - Parameters:
    ///   - showsFullScreen: the station's picture is watched full screen.
    ///   - isCurrent: the station is the one tuned in.
    ///   - wantsToPlay: the audio plays or is on its way (see
    ///     `AudioPlayer.wantsToPlay`).
    static func action(
        showsFullScreen: Bool,
        isCurrent: Bool,
        wantsToPlay: Bool
    ) -> StationPress {
        if showsFullScreen { return .openPlayer }
        return isCurrent && !wantsToPlay ? .resume : .tuneIn
    }
}
