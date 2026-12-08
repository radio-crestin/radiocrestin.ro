import CoreGraphics
import XCTest
@testable import RadioCrestinTV

/// The remote on a clip's progress bar (`ScrubState`): the head follows
/// every move of the thumb, circling turns it finely, Left and Right jump
/// and run on while held, and the clip seeks once, when the remote lets go.
final class RemoteScrubTests: XCTestCase {
    private let song: Double = 240      // 4 min: a slide across is 80 s
    private let sermon: Double = 3600   // 1 h: a slide across is 20 min

    // MARK: - Sliding

    func test_the_head_follows_every_move_of_the_thumb() {
        var scrub = ScrubState()
        let surface = SlideScrub.surfaceWidth
        var heads: [Double] = []
        for step in 1...8 {
            let x = surface * CGFloat(step) / 8
            XCTAssertNil(scrub.apply(.slid(CGPoint(x: x, y: 0)), position: 60, duration: song))
            heads.append(scrub.target ?? -1)
        }
        // In step with the thumb: every move moves it, by the same amount.
        XCTAssertEqual(heads.first ?? 0, 70, accuracy: 0.001)
        XCTAssertEqual(heads.last ?? 0, 140, accuracy: 0.001)
        for (before, after) in zip(heads, heads.dropFirst()) {
            XCTAssertEqual(after - before, 10, accuracy: 0.001)
        }
    }

    func test_the_clip_seeks_once_where_the_thumb_is_lifted() {
        var scrub = ScrubState()
        let surface = SlideScrub.surfaceWidth
        _ = scrub.apply(.slid(CGPoint(x: surface / 4, y: 0)), position: 60, duration: song)
        _ = scrub.apply(.slid(CGPoint(x: -surface / 4, y: 0)), position: 61, duration: song)

        let seekTo = scrub.apply(.slideEnded, position: 62, duration: song)

        XCTAssertEqual(seekTo ?? -1, 40, accuracy: 0.001)
        XCTAssertNil(scrub.target)
    }

    func test_a_cancelled_slide_seeks_nowhere() {
        var scrub = ScrubState()
        _ = scrub.apply(.slid(CGPoint(x: 300, y: 0)), position: 60, duration: song)
        XCTAssertNil(scrub.apply(.slideCancelled, position: 60, duration: song))
        XCTAssertFalse(scrub.isScrubbing)
    }

    func test_the_head_stays_inside_the_clip() {
        var scrub = ScrubState()
        let surface = SlideScrub.surfaceWidth
        _ = scrub.apply(.slid(CGPoint(x: -surface * 4, y: 0)), position: 30, duration: song)
        XCTAssertEqual(scrub.target, 0)
        _ = scrub.apply(.slid(CGPoint(x: surface * 8, y: 0)), position: 30, duration: song)
        XCTAssertEqual(scrub.target, song)
    }

    func test_a_slide_across_moves_a_third_of_the_clip_between_a_minute_and_20() {
        XCTAssertEqual(SlideScrub.secondsPerSurface(duration: 90), 60)
        XCTAssertEqual(SlideScrub.secondsPerSurface(duration: song), 80)
        XCTAssertEqual(SlideScrub.secondsPerSurface(duration: sermon), 1200)
        XCTAssertEqual(SlideScrub.secondsPerSurface(duration: 3 * sermon), 1200)
    }

    func test_nothing_moves_until_the_clip_says_how_long_it_is() {
        var scrub = ScrubState()
        XCTAssertNil(scrub.apply(.slid(CGPoint(x: 500, y: 0)), position: 0, duration: 0))
        XCTAssertNil(scrub.apply(.arrowHeld(1, for: 0), position: 0, duration: 0))
        XCTAssertNil(scrub.apply(.slideEnded, position: 0, duration: 0))
    }

    // MARK: - Circling

    /// Points around a circle, clockwise on the screen (y down).
    private func circle(turns: Double, radius: CGFloat = 200, clockwise: Bool = true) -> [CGPoint] {
        let steps = Int(turns * 36)
        return (0...steps).map { step in
            let angle = Double(step) / 36 * 2 * .pi * (clockwise ? 1 : -1)
            return CGPoint(
                x: radius * CGFloat(sin(angle)),
                y: radius * CGFloat(1 - cos(angle))
            )
        }
    }

    func test_circling_clockwise_moves_on_finely() {
        var slide = SlideScrub(start: 600, duration: sermon)
        var heads: [Double] = []
        for point in circle(turns: 3) { heads.append(slide.move(to: point)) }

        XCTAssertTrue(slide.isCircling)
        // Past the first half turn, each turn moves 30 s.
        let oneTurnLater = heads[heads.count - 37]
        XCTAssertEqual((heads.last ?? 0) - oneTurnLater, SlideScrub.secondsPerTurn, accuracy: 1)
        // Fine: three turns move far less than a slide across the surface.
        XCTAssertLessThan(abs((heads.last ?? 0) - 600), 200)
    }

    func test_circling_counterclockwise_goes_back() {
        var slide = SlideScrub(start: 600, duration: sermon)
        var head = 600.0
        var afterHalfTurn = 600.0
        for (index, point) in circle(turns: 2, clockwise: false).enumerated() {
            head = slide.move(to: point)
            if index == 24 { afterHalfTurn = head }
        }
        XCTAssertLessThan(head, afterHalfTurn - SlideScrub.secondsPerTurn)
    }

    func test_a_wavy_slide_is_no_circling() {
        var slide = SlideScrub(start: 60, duration: song)
        for step in 0...40 {
            let x = CGFloat(step) * 24
            _ = slide.move(to: CGPoint(x: x, y: step.isMultiple(of: 2) ? 0 : 12))
        }
        XCTAssertFalse(slide.isCircling)
    }

    // MARK: - Left and Right

    func test_a_click_jumps_10_seconds() {
        var scrub = ScrubState()
        XCTAssertNil(scrub.apply(.arrowHeld(-1, for: 0), position: 95, duration: song))
        XCTAssertEqual(scrub.target, 85)
        XCTAssertNil(scrub.apply(.arrowHeld(-1, for: 0.15), position: 95, duration: song))
        XCTAssertEqual(scrub.apply(.arrowReleased, position: 95, duration: song), 85)
    }

    func test_quick_clicks_add_up_from_the_last_target() {
        var scrub = ScrubState()
        _ = scrub.apply(.arrowHeld(1, for: 0), position: 30, duration: song)
        _ = scrub.apply(.arrowReleased, position: 30, duration: song)
        // The player already stands at 40 (`AudioPlayer.seek(to:)`).
        _ = scrub.apply(.arrowHeld(1, for: 0), position: 40, duration: song)
        XCTAssertEqual(scrub.apply(.arrowReleased, position: 40, duration: song), 50)
    }

    func test_held_it_runs_on_faster_the_longer_it_is_held() {
        let hold = HoldScrub(start: 0, direction: 1, duration: 10_000)
        let runsAfter = HoldScrub.runsAfter
        XCTAssertEqual(hold.target(heldFor: runsAfter), 10, accuracy: 0.001)
        XCTAssertEqual(hold.target(heldFor: runsAfter + 1), 30, accuracy: 0.001)
        XCTAssertEqual(hold.target(heldFor: runsAfter + 2), 10 + 30 + 30, accuracy: 0.001)
        XCTAssertEqual(hold.target(heldFor: runsAfter + 5), 10 + 30 + 150 + 180, accuracy: 0.001)
    }

    func test_a_slide_goes_on_from_where_a_click_left_the_head() {
        var scrub = ScrubState()
        _ = scrub.apply(.arrowHeld(1, for: 0), position: 30, duration: song)
        _ = scrub.apply(.slid(CGPoint(x: SlideScrub.surfaceWidth / 8, y: 0)), position: 30, duration: song)
        XCTAssertEqual(scrub.target ?? -1, 50, accuracy: 0.001)
    }

    // MARK: - Clicking to land

    func test_a_click_on_the_surface_lands_the_head() {
        var scrub = ScrubState()
        _ = scrub.apply(.slid(CGPoint(x: SlideScrub.surfaceWidth / 2, y: 0)), position: 60, duration: song)
        XCTAssertEqual(scrub.commit() ?? -1, 100, accuracy: 0.001)
        // The thumb lifted afterwards seeks nothing more.
        XCTAssertNil(scrub.apply(.slideEnded, position: 100, duration: song))
    }

    // MARK: - The jump shown

    func test_long_jumps_show_minutes() {
        XCTAssertEqual(SeekJump.text(30), "+30 s")
        XCTAssertEqual(SeekJump.text(-20), "−20 s")
        XCTAssertEqual(SeekJump.text(80), "+1:20")
        XCTAssertEqual(SeekJump.text(-600), "−10:00")
    }
}
