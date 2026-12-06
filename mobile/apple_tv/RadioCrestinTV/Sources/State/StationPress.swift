import Foundation

/// What a press on a station's card does on the home screen.
enum StationPress: Equatable {
    /// Plays the station. The listener stays on the home screen.
    case tuneIn
    /// The station is the current one, paused or stopped: it plays again.
    case resume
    /// Opens Now Playing.
    case openPlayer

    /// A radio plays where the listener is: changing the station takes
    /// one press, as on the phone, and the home screen says what plays.
    /// Every press opened Now Playing at first, which had to be closed
    /// to pick another station. A second press, on the station that
    /// plays, opens it.
    ///
    /// A TV or a playlist station opens Now Playing at once: its picture
    /// and its controls are there.
    ///
    /// - Parameters:
    ///   - isCurrent: the station is the one tuned in.
    ///   - wantsToPlay: the audio plays or is on its way (see
    ///     `AudioPlayer.wantsToPlay`).
    static func action(
        kind: StationKind,
        isCurrent: Bool,
        wantsToPlay: Bool
    ) -> StationPress {
        guard kind == .radio else { return .openPlayer }
        guard isCurrent else { return .tuneIn }
        return wantsToPlay ? .openPlayer : .resume
    }
}
