import XCTest
@testable import RadioCrestinTV

/// The verse of the day: shown from the saved copy until it stops being
/// the day's, and the day is Romania's.
@MainActor
final class DailyVerseStoreTests: XCTestCase {
    private let verse = DailyVerse(
        reference: "Psalmii 23:1", text: "Domnul este Păstorul meu",
        translation: "RCCV", imageURL: nil, date: "2026-12-06"
    )

    private func suite() -> UserDefaults {
        UserDefaults(suiteName: UUID().uuidString)!
    }

    func test_a_fetched_verse_shows_and_is_kept_for_the_next_launch() async {
        let defaults = suite()
        let verse = self.verse
        let store = DailyVerseStore(defaults: defaults) { _ in
            (verse, Date().addingTimeInterval(3600))
        }
        let answered = await store.refresh()
        XCTAssertTrue(answered)
        XCTAssertEqual(store.verse, verse)

        let nextLaunch = DailyVerseStore(defaults: defaults) { _ in
            throw APIError.empty
        }
        XCTAssertEqual(nextLaunch.verse, verse)
    }

    func test_a_verse_past_its_day_is_not_shown_on_launch() async {
        let defaults = suite()
        let verse = self.verse
        let store = DailyVerseStore(defaults: defaults) { _ in
            (verse, Date().addingTimeInterval(-1))
        }
        await store.refresh()

        let nextLaunch = DailyVerseStore(defaults: defaults) { _ in
            throw APIError.empty
        }
        XCTAssertNil(nextLaunch.verse)
    }

    func test_a_failed_fetch_keeps_the_verse_shown() async {
        let defaults = suite()
        let verse = self.verse
        var fails = false
        let store = DailyVerseStore(defaults: defaults) { _ in
            if fails { throw APIError.empty }
            return (verse, Date().addingTimeInterval(3600))
        }
        await store.refresh()
        fails = true
        let answered = await store.refresh()
        XCTAssertFalse(answered)
        XCTAssertEqual(store.verse, verse)
    }

    func test_the_day_starts_at_midnight_in_romania() {
        // 22:30 UTC on 6 December is 00:30 on the 7th in Bucharest (UTC+2).
        let late = ISO8601DateFormatter().date(from: "2026-12-06T22:30:00Z")!
        let start = DailyVerseStore.romanianDayStart(of: late)
        XCTAssertEqual(
            ISO8601DateFormatter().string(from: start), "2026-12-06T22:00:00Z"
        )
    }
}
