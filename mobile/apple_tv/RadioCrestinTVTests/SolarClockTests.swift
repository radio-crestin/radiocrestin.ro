import XCTest
@testable import RadioCrestinTV

/// Day and night for the background pictures, in Bucharest.
final class SolarClockTests: XCTestCase {
    private let bucharest = SolarClock.place(
        for: TimeZone(identifier: "Europe/Bucharest")!
    )

    private func date(_ text: String) -> Date {
        let formatter = ISO8601DateFormatter()
        return formatter.date(from: text)!
    }

    func test_noon_is_day_and_midnight_is_night() {
        XCTAssertFalse(SolarClock.isDark(at: date("2026-12-06T10:00:00Z"), in: bucharest))
        XCTAssertTrue(SolarClock.isDark(at: date("2026-12-06T22:00:00Z"), in: bucharest))
        XCTAssertFalse(SolarClock.isDark(at: date("2026-06-21T10:00:00Z"), in: bucharest))
    }

    func test_a_winter_evening_is_dark_soon_after_sunset() {
        // Sunset in Bucharest on 6 December is near 16:35 local (14:35 UTC).
        XCTAssertFalse(SolarClock.isDark(at: date("2026-12-06T14:15:00Z"), in: bucharest))
        XCTAssertTrue(SolarClock.isDark(at: date("2026-12-06T15:30:00Z"), in: bucharest))
    }

    func test_a_summer_evening_is_still_light_at_nine() {
        // 21:00 local on 21 June (18:00 UTC): sunset is near 21:00, dusk later.
        XCTAssertFalse(SolarClock.isDark(at: date("2026-06-21T18:00:00Z"), in: bucharest))
        XCTAssertTrue(SolarClock.isDark(at: date("2026-06-21T20:30:00Z"), in: bucharest))
    }

    func test_another_zone_takes_its_offset_as_longitude() {
        let place = SolarClock.place(for: TimeZone(identifier: "America/New_York")!)
        XCTAssertEqual(place.longitude, -75, accuracy: 0.01)
    }
}
