import XCTest
@testable import RadioCrestinTV

/// When a picked station loads: at once, or, in a run of quick presses,
/// once they stop.
final class StationLoadScheduleTests: XCTestCase {

    func test_the_first_pick_loads_at_once() {
        var schedule = StationLoadSchedule()
        XCTAssertEqual(schedule.picked(at: 100), .now)
    }

    func test_a_pick_long_after_the_last_loads_at_once() {
        var schedule = StationLoadSchedule()
        _ = schedule.picked(at: 100)
        XCTAssertEqual(schedule.picked(at: 100 + StationLoadSchedule.runGap + 0.01), .now)
        XCTAssertEqual(schedule.picked(at: 105), .now)
    }

    /// The listener's pace, with a margin: the run's next press comes
    /// within the wait and replaces the station.
    func test_a_quick_pick_waits_a_little_longer_than_the_gap() throws {
        var schedule = StationLoadSchedule()
        _ = schedule.picked(at: 100)
        XCTAssertEqual(try wait(schedule.picked(at: 100.2)), 0.25, accuracy: 1e-9)
        XCTAssertEqual(try wait(schedule.picked(at: 100.44)), 0.3, accuracy: 1e-9)
    }

    func test_the_wait_stays_between_its_bounds() throws {
        var schedule = StationLoadSchedule()
        _ = schedule.picked(at: 100)
        XCTAssertEqual(try wait(schedule.picked(at: 100.01)), 0.15)
        XCTAssertEqual(try wait(schedule.picked(at: 100.55)), 0.4)
    }

    /// A run of five presses 0.2 s apart: only the first loads at once,
    /// and each later one waits past the next press.
    func test_in_a_run_only_the_first_pick_loads_at_once() throws {
        var schedule = StationLoadSchedule()
        let loads = (0..<5).map { schedule.picked(at: 100 + Double($0) * 0.2) }
        XCTAssertEqual(loads.first, .now)
        for load in loads.dropFirst() {
            XCTAssertGreaterThan(try wait(load), 0.2)
        }
    }

    /// A clock that went back (it never should) starts the station.
    func test_a_pick_before_the_last_loads_at_once() {
        var schedule = StationLoadSchedule()
        _ = schedule.picked(at: 100)
        XCTAssertEqual(schedule.picked(at: 99.9), .now)
    }

    private struct LoadsAtOnce: Error {}

    /// The seconds a settling load waits; throws, failing the test, for
    /// one that loads at once.
    private func wait(_ load: StationLoadSchedule.Load) throws -> TimeInterval {
        guard case .afterSettling(let seconds) = load else { throw LoadsAtOnce() }
        return seconds
    }
}
