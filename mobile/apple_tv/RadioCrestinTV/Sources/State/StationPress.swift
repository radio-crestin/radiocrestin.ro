import Foundation

/// What a press on a station's card does on the home screen.
enum StationPress: Equatable {
    /// Plays the station. The listener stays on the home screen.
    case tuneIn
    /// The station is the current one, paused or stopped: it plays again.
    case resume
    /// Plays the station, or plays it again (`resumes`), and shows its
    /// video alone, the screen's buttons and rows faded out, until the
    /// next press brings them back.
    case watch(resumes: Bool)
    /// Opens Now Playing.
    case openPlayer

    /// The app is one screen: the player on top, the stations under it.
    /// A press plays the station and leaves the listener in the rows, as
    /// the user asked ("when selecting a station, keep the list open");
    /// the station that plays again goes on, a paused one plays again.
    /// A station with a video (TV, a playlist's video) plays it in the
    /// same way and shows it alone at once, as the user asked ("directly
    /// when pressing on a video, open it"). YouTube clips, which Apple TV
    /// cannot play, open the full-screen player that sends them to the
    /// YouTube app.
    ///
    /// - Parameters:
    ///   - showsFullScreen: the station's clips open in the YouTube app.
    ///   - isCurrent: the station is the one tuned in.
    ///   - wantsToPlay: the audio plays or is on its way (see
    ///     `AudioPlayer.wantsToPlay`).
    ///   - hasVideo: the station plays a video, or will start with one.
    static func action(
        showsFullScreen: Bool,
        isCurrent: Bool,
        wantsToPlay: Bool,
        hasVideo: Bool
    ) -> StationPress {
        if showsFullScreen { return .openPlayer }
        let resumes = isCurrent && !wantsToPlay
        if hasVideo { return .watch(resumes: resumes) }
        return resumes ? .resume : .tuneIn
    }
}
