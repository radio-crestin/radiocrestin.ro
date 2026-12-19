import Foundation

/// When a station the listener picked starts loading: at once, or, in a
/// run of quick presses of previous / next, once the presses stop, so that
/// only the station the listener stops on loads.
///
/// A pick less than `runGap` after the one before is part of a run. Its
/// station waits a little longer than the gap between the two picks (the
/// listener's own pace) before it loads, and the run's next press comes
/// within that wait and replaces it. The first pick of a run loads at
/// once: it may well be the only one. The screen follows every pick at
/// once either way.
///
/// Five next presses 0.2 s apart loaded five stations, each cut off by the
/// next one, each costing the main thread its item and the network its
/// first requests (measured on the tvOS 26.5 simulator).
struct StationLoadSchedule {
    enum Load: Equatable {
        case now
        /// After this many seconds without another pick.
        case afterSettling(TimeInterval)
    }

    /// Picks closer than this, in seconds, are a run.
    static let runGap: TimeInterval = 0.6

    /// How much longer than the listener's pace a run's station waits.
    static let paceMargin = 1.25

    /// The shortest and the longest wait of a run's station: quick runs
    /// still let the screen settle, slow ones do not keep the last station
    /// waiting long.
    static let settleRange: ClosedRange<TimeInterval> = 0.15...0.4

    /// When the last station was picked, in monotonic seconds.
    private var lastPickAt: TimeInterval?

    /// A station was picked at `now` (monotonic seconds): when it loads.
    mutating func picked(at now: TimeInterval) -> Load {
        defer { lastPickAt = now }
        guard let last = lastPickAt, now >= last, now - last < Self.runGap
        else { return .now }
        let settle = (now - last) * Self.paceMargin
        return .afterSettling(
            min(max(settle, Self.settleRange.lowerBound), Self.settleRange.upperBound)
        )
    }
}
