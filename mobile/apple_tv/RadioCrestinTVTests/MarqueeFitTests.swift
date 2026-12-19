import XCTest
@testable import RadioCrestinTV

/// A marquee line: when it's too long for its room, what it shows between
/// passes, and how long a pass takes.
final class MarqueeFitTests: XCTestCase {
    func test_a_line_that_fits_has_no_overflow() {
        XCTAssertNil(MarqueeFit.overflow(text: 800, room: 1200))
        XCTAssertNil(MarqueeFit.overflow(text: 1200, room: 1200))
        XCTAssertNil(MarqueeFit.overflow(text: 1200.6, room: 1200), "a point of slack for rounding")
    }

    func test_a_longer_line_runs_past_its_room_by_the_difference() {
        XCTAssertEqual(MarqueeFit.overflow(text: 1500, room: 1200), 300)
    }

    func test_nothing_runs_over_before_the_room_is_measured() {
        XCTAssertNil(MarqueeFit.overflow(text: 1500, room: 0))
    }

    func test_a_long_line_ends_in_an_ellipsis_between_passes_only() {
        XCTAssertTrue(MarqueeFit.showsTruncated(truncatesAtRest: true, overflow: 300, isPassing: false))
        XCTAssertFalse(MarqueeFit.showsTruncated(truncatesAtRest: true, overflow: 300, isPassing: true),
                       "the whole line while it slides")
    }

    func test_a_line_that_fits_never_shows_an_ellipsis() {
        XCTAssertFalse(MarqueeFit.showsTruncated(truncatesAtRest: true, overflow: nil, isPassing: false))
    }

    func test_without_the_ellipsis_a_long_line_is_only_cut() {
        XCTAssertFalse(MarqueeFit.showsTruncated(truncatesAtRest: false, overflow: 300, isPassing: false))
    }

    func test_a_pass_slides_at_a_readable_pace() {
        XCTAssertEqual(MarqueeFit.slideDuration(for: 300), 5, accuracy: 0.001)
        XCTAssertEqual(MarqueeFit.slideDuration(for: -10), 0)
    }
}
