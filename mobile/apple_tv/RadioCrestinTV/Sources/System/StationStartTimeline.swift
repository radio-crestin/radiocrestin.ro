import Foundation
import os

/// Times how a station starts, from the listener's press to its audio, so
/// that a slow start can be pinned on the screen or on the stream.
///
/// Each start logs one line once AVPlayer plays it, or once another press
/// replaced it, in milliseconds from the press (subsystem
/// `ro.radiocrestin.tv`, category `StationStart`):
///
///     rve-timisoara: handled 2, update 4, frame 9, item 11, ready 402, playing 518
///
/// Read it with `log stream --predicate 'category == "StationStart"'`
/// (`xcrun simctl spawn booted log …` on the simulator). Each start is also
/// a signpost interval, "Station start", for Instruments.
@MainActor
final class StationStartTimeline {
    static let shared = StationStartTimeline()

    /// The moments of a start, in the order they come.
    enum Milestone: String, CaseIterable {
        /// The press's handler returned.
        case handled
        /// The frame that shows the press's result starts its update: the
        /// work queued on the main thread meanwhile is done.
        case update
        /// That frame was committed: SwiftUI's update and Core Animation's
        /// commit are done, and it is on its way to the screen.
        case frame
        /// The stream's item went to AVPlayer.
        case item
        /// AVPlayer can play the item.
        case ready
        /// AVPlayer plays it (`timeControlStatus == .playing`).
        case playing
    }

    /// One start: a press, and the station it asked for.
    struct Start {
        let id: Int
        let pressedAt: TimeInterval
        fileprivate(set) var station: String?
        fileprivate(set) var marks: [Milestone: TimeInterval] = [:]

        /// Seconds from the press to `milestone`; nil before it.
        func elapsed(to milestone: Milestone) -> TimeInterval? {
            marks[milestone].map { $0 - pressedAt }
        }
    }

    /// The start being timed, the last one.
    private(set) var current: Start?

    /// Called at each milestone. For the start-time benchmark.
    var onMilestone: ((Start, Milestone) -> Void)?

    /// A press within this long before a station begins is the one that
    /// asked for it: a run of presses waits for the last one to settle.
    private static let pressLifetime: TimeInterval = 2

    private let log = Logger(subsystem: "ro.radiocrestin.tv", category: "StationStart")
    private let signposter = OSSignposter(
        subsystem: "ro.radiocrestin.tv", category: "StationStart"
    )
    private var interval: (id: OSSignpostID, state: OSSignpostIntervalState)?
    private var nextID = 1
    /// A press was noted and its frame not committed yet: further calls in
    /// the same turn of the run loop belong to the same press.
    private var isPressInFlight = false

    /// Monotonic seconds.
    static var now: TimeInterval { ProcessInfo.processInfo.systemUptime }

    /// The listener pressed something that may start a station. Calls
    /// before the frame that answers it are the same press.
    func pressed() {
        guard !isPressInFlight else { return }
        isPressInFlight = true
        if let unfinished = current, unfinished.station != nil,
           unfinished.marks[.playing] == nil {
            finish(unfinished, note: " (replaced before it played)")
        }
        endInterval()
        let start = Start(id: nextID, pressedAt: Self.now)
        nextID += 1
        current = start
        let signpostID = signposter.makeSignpostID()
        interval = (signpostID, signposter.beginInterval("Station start", id: signpostID))
        RunLoopFrame.beforeUpdate { [weak self] in
            self?.reached(.update, start: start.id)
        }
        RunLoopFrame.afterCommit { [weak self] in
            self?.isPressInFlight = false
            self?.reached(.frame, start: start.id)
        }
    }

    /// The press's handler returned.
    func handled() {
        guard let id = current?.id else { return }
        reached(.handled, start: id)
    }

    /// `station` (its slug) starts: timed from the press that asked for it,
    /// or from now when nothing was pressed (a playlist that moved on). A
    /// station that waited for a run of presses to settle and now loads
    /// goes on with its press's start.
    func began(_ station: String) {
        if let current, current.station == nil || current.station == station,
           current.marks[.playing] == nil,
           Self.now - current.pressedAt < Self.pressLifetime {
            self.current?.station = station
            return
        }
        pressed()
        current?.station = station
    }

    /// The current start reached `milestone`; only the first time counts.
    func reached(_ milestone: Milestone) {
        guard let id = current?.id else { return }
        reached(milestone, start: id)
    }

    private func reached(_ milestone: Milestone, start id: Int) {
        guard var start = current, start.id == id,
              start.marks[milestone] == nil
        else { return }
        start.marks[milestone] = Self.now
        current = start
        if let interval {
            signposter.emitEvent(
                "Milestone", id: interval.id, "\(milestone.rawValue, privacy: .public)"
            )
        }
        onMilestone?(start, milestone)
        if milestone == .playing { finish(start) }
    }

    private func finish(_ start: Start, note: String = "") {
        endInterval()
        let line = Milestone.allCases.compactMap { milestone in
            start.elapsed(to: milestone).map {
                "\(milestone.rawValue) \(Int(($0 * 1000).rounded()))"
            }
        }.joined(separator: ", ")
        log.notice(
            "\(start.station ?? "?", privacy: .public): \(line, privacy: .public)\(note, privacy: .public)"
        )
    }

    private func endInterval() {
        guard let interval else { return }
        signposter.endInterval("Station start", interval.state)
        self.interval = nil
    }
}
