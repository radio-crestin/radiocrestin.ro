import CoreGraphics
import Foundation

/// What the Siri Remote does to a clip's progress bar in focus, as in
/// Apple's player: the thumb sliding on the touch surface, or circling on
/// it, and the left and right clicks, held or not.
enum RemoteScrubInput: Equatable {
    /// The thumb slid this far since it started to slide (the pan's
    /// translation, in the points the touch surface reports).
    case slid(CGPoint)
    /// The thumb was lifted: the clip goes where the head is.
    case slideEnded
    /// The system took the slide: the head goes back.
    case slideCancelled
    /// Left (-1) or right (1) is down, for this long so far.
    case arrowHeld(Int, for: TimeInterval)
    /// Left or right is up: the clip goes where the head is.
    case arrowReleased
}

/// Where the remote moves the head of a clip's progress bar, and where the
/// clip seeks once the thumb is lifted or the button let go. The head
/// follows every move of the thumb; the clip seeks once, at the end.
struct ScrubState {
    /// Where the head stands while the remote moves it; nil otherwise.
    private(set) var target: Double?
    private var slide: SlideScrub?
    private var hold: HoldScrub?

    var isScrubbing: Bool { target != nil }

    /// Applies `input` to a clip at `position` of `duration` seconds;
    /// returns where the clip seeks when the input ends the scrub.
    mutating func apply(
        _ input: RemoteScrubInput, position: Double, duration: Double
    ) -> Double? {
        // Nothing to move through until the clip says how long it is.
        guard duration > 0 else {
            self = ScrubState()
            return nil
        }
        switch input {
        case .slid(let translation):
            if slide == nil {
                slide = SlideScrub(start: target ?? position, duration: duration)
            }
            target = slide?.move(to: translation)
            return nil
        case .slideEnded:
            return commit()
        case .slideCancelled:
            self = ScrubState()
            return nil
        case .arrowHeld(let direction, let heldFor):
            if hold?.direction != direction {
                hold = HoldScrub(
                    start: target ?? position, direction: direction, duration: duration
                )
            }
            target = hold?.target(heldFor: heldFor)
            return nil
        case .arrowReleased:
            return commit()
        }
    }

    /// Ends the scrub: where the clip seeks (a click on the touch surface
    /// while the thumb moves the head, or the end of the input).
    mutating func commit() -> Double? {
        let seekTo = target
        self = ScrubState()
        return seekTo
    }
}

/// The thumb on the touch surface: sliding moves the head with it, in
/// step with every move; circling on the surface (the clickpad's ring on
/// the newer remote) turns it finely, clockwise forward.
struct SlideScrub {
    /// The points a pan reports for a slide across the whole touch surface.
    static let surfaceWidth: CGFloat = 1920
    /// A turn of the thumb around the surface moves this many seconds.
    static let secondsPerTurn: Double = 30
    /// The slide turns into circling past half a turn.
    static let circlingAfter = Double.pi
    /// Moves shorter than this keep their direction: a still thumb's
    /// jitter turns nothing.
    static let minimumStep: CGFloat = 6

    /// A slide across the whole touch surface moves the head this far: a
    /// third of the clip, at least a minute, at most 20 minutes, so a
    /// short clip is not too quick to move through and a long one still
    /// goes far.
    static func secondsPerSurface(duration: Double) -> Double {
        min(max(duration / 3, 60), 20 * 60)
    }

    let start: Double
    let duration: Double

    private var lastPoint = CGPoint.zero
    private var lastAngle: Double?
    /// How far the thumb's direction turned, clockwise positive.
    private var turned: Double = 0
    /// Once it circles: the head and the turning at that moment.
    private var circling: (head: Double, turned: Double)?
    private var head: Double

    init(start: Double, duration: Double) {
        self.start = start
        self.duration = duration
        head = start
    }

    var isCircling: Bool { circling != nil }

    /// The head for the thumb `translation` from where it started.
    mutating func move(to translation: CGPoint) -> Double {
        followTurning(to: translation)
        if let circling {
            head = circling.head + (turned - circling.turned) / (2 * .pi) * Self.secondsPerTurn
        } else {
            let share = Double(translation.x / Self.surfaceWidth)
            head = start + share * Self.secondsPerSurface(duration: duration)
            if abs(turned) > Self.circlingAfter { circling = (head, turned) }
        }
        head = min(max(0, head), duration)
        return head
    }

    /// Adds how much the thumb's direction turned since its last move;
    /// screen coordinates (y down) make clockwise positive.
    private mutating func followTurning(to point: CGPoint) {
        let dx = point.x - lastPoint.x
        let dy = point.y - lastPoint.y
        guard hypot(dx, dy) >= Self.minimumStep else { return }
        let angle = atan2(Double(dy), Double(dx))
        if let lastAngle {
            var change = angle - lastAngle
            if change > .pi { change -= 2 * .pi }
            if change < -.pi { change += 2 * .pi }
            turned += change
        }
        lastAngle = angle
        lastPoint = point
    }
}

/// Left or right held: a click jumps 10 s at once, then the head runs on,
/// faster the longer the button is held (as on Android TV,
/// `TvSeekScrub`).
struct HoldScrub {
    static let jump: Double = 10
    /// A click is shorter: the head only runs once the button is held.
    static let runsAfter: TimeInterval = 0.4

    let start: Double
    let direction: Int
    let duration: Double

    func target(heldFor: TimeInterval) -> Double {
        let moved = Self.jump + Self.distance(running: heldFor - Self.runsAfter)
        return min(max(0, start + Double(direction) * moved), duration)
    }

    /// Seconds of clip covered after running this long: 20 s a second,
    /// 60 after 1.5 s, 180 after 4 s.
    static func distance(running time: TimeInterval) -> Double {
        guard time > 0 else { return 0 }
        let tiers: [(until: TimeInterval, speed: Double)] = [
            (1.5, 20), (4, 60), (.infinity, 180)
        ]
        var covered = 0.0
        var from: TimeInterval = 0
        for tier in tiers where time > from {
            covered += (min(time, tier.until) - from) * tier.speed
            from = tier.until
        }
        return covered
    }
}
