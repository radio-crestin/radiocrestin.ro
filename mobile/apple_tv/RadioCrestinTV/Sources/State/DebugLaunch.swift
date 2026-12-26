#if DEBUG
import Foundation

/// Launch arguments of a debug build, for simulator screenshots:
/// `-openStation <slug>` plays that station and rests on its playing
/// screen, as a Top Shelf link does (`simctl openurl` does the same, but
/// tvOS asks first, "Open in …?", and only a remote answers);
/// `-songTitle <text>` and `-songArtist <text>` name the song shown, to try
/// a long one; `-reportsAPI <base>` sends the lyrics reports to another API
/// (e.g. `http://127.0.0.1:8199/api/v1`, a local backend), before
/// production has their endpoint; `-reportLyrics open` opens "Raportează
/// versurile" over the station's song, and `-reportLyrics <reason>` (e.g.
/// `typos`) picks that reason too, as a press would: a simulator without
/// the Simulator app takes no remote presses; `-openReviews 1` opens
/// that station's reviews over its page, `-openSettingsMenu 1` the page's
/// Settings menu, `-reviewStars <0-5>` and
/// `-reviewMessage <text>` the form over them, filled in (never sent);
/// `-clickAfter <seconds>` clicks once then (see `clickAfter`), and
/// `-pauseAfter <seconds>` presses Play/Pause (see `pauseAfter`),
/// `-nextAfter <seconds>` channel-up (see `nextAfter`), and `-wakeAfter
/// <seconds>` swipes (see `wakeAfter`).
enum DebugLaunch {
    static var stationLink: URL? {
        value(of: "-openStation").flatMap { URL(string: "radiocrestin://\($0)") }
    }

    static var songTitle: String? { value(of: "-songTitle") }

    static var songArtist: String? { value(of: "-songArtist") }

    /// `-clickAfter <seconds>`: a click that long after launch, reported as
    /// the window's recognizer reports one (`RemoteActivityRecognizer`), to
    /// try a click on a resting screen: `simctl` can't press the remote.
    static var clickAfter: Double? { value(of: "-clickAfter").flatMap(Double.init) }

    /// `-pauseAfter <seconds>`: Play/Pause that long after launch, as the
    /// remote's button does on the resting screen (the station pauses, the
    /// screen rests on), to try what rests while paused.
    static var pauseAfter: Double? { value(of: "-pauseAfter").flatMap(Double.init) }

    /// `-nextAfter <seconds>[,<seconds>…]`: the remote's channel-up then
    /// (the next station, its page shown), to watch a station change frame
    /// by frame.
    static var nextAfter: [Double] {
        (value(of: "-nextAfter") ?? "").split(separator: ",").compactMap { Double($0) }
    }

    /// `-wakeAfter <seconds>`: a swipe on the resting screen then, which
    /// only wakes it.
    static var wakeAfter: Double? { value(of: "-wakeAfter").flatMap(Double.init) }

    /// The click of `clickAfter`: it wakes a resting screen, as a click
    /// does, or is only a use of the remote.
    @MainActor
    static func click() async {
        let monitor = ActivityMonitor.shared
        guard monitor.swallowsNextInput else {
            monitor.noteActivity()
            return
        }
        monitor.wakingInputBegan(byClick: true)
        try? await Task.sleep(for: .milliseconds(120))
        monitor.wakingInputEnded()
    }

    static var reportsAPI: String? { value(of: "-reportsAPI") }

    static var reportLyrics: String? { value(of: "-reportLyrics") }

    static var opensReviews: Bool { value(of: "-openReviews") != nil }

    /// `-openSettingsMenu 1`: the station page opens with Settings' menu
    /// open above it, its first row in focus.
    static var opensSettingsMenu: Bool { value(of: "-openSettingsMenu") != nil }

    static var reviewStars: Int? {
        value(of: "-reviewStars").flatMap(Int.init).map { min(max($0, 0), 5) }
    }

    static var reviewMessage: String? { value(of: "-reviewMessage") }

    private static func value(of name: String) -> String? {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: name),
              arguments.indices.contains(index + 1)
        else { return nil }
        return arguments[index + 1]
    }
}
#endif
