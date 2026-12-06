import Foundation

/// What a press on a station's card does on the home screen.
enum StationPress: Equatable {
    /// Plays the station. The player then takes the focus, the rows go
    /// back to their resting place, and the screen rests soon after.
    case tuneIn
    /// The station is the current one, paused or stopped: it plays again,
    /// and the player takes the focus as for `tuneIn`.
    case resume
    /// The video that plays shows alone at once, the screen faded out,
    /// until the next press brings it back.
    case watch
    /// Opens Now Playing.
    case openPlayer

    /// The app is one screen: the player on top, the stations under it.
    /// A press plays the station where the listener is, and the player
    /// takes the focus so that what plays is easy to see; the station that
    /// plays goes on, a paused one plays again. A press on the video that
    /// plays shows it alone, as the user asked ("directly when pressing on
    /// a video, open it"). YouTube clips, which Apple TV cannot play, open
    /// the full-screen player that sends them to the YouTube app.
    ///
    /// - Parameters:
    ///   - showsFullScreen: the station's clips open in the YouTube app.
    ///   - isCurrent: the station is the one tuned in.
    ///   - wantsToPlay: the audio plays or is on its way (see
    ///     `AudioPlayer.wantsToPlay`).
    ///   - showsVideo: what plays is a video (TV, a playlist's video).
    static func action(
        showsFullScreen: Bool,
        isCurrent: Bool,
        wantsToPlay: Bool,
        showsVideo: Bool
    ) -> StationPress {
        if showsFullScreen { return .openPlayer }
        guard isCurrent else { return .tuneIn }
        if !wantsToPlay { return .resume }
        return showsVideo ? .watch : .tuneIn
    }
}
