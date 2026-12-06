import XCTest
@testable import RadioCrestinTV

/// The background pictures: day ones by day, night ones after dusk, each
/// shown once before any repeats.
@MainActor
final class BackgroundGalleryTests: XCTestCase {
    private func picture(_ id: Int, _ time: String) -> BackgroundGallery.Picture {
        .init(id: id, url: "https://images.unsplash.com/photo-\(id)",
              description: "", photographer: "", timeOfDay: time)
    }

    private func gallery(dark: Bool) async -> (BackgroundGallery, DarkSwitch) {
        let darkness = DarkSwitch(dark)
        let list = [picture(1, "day"), picture(2, "day"), picture(3, "night"),
                    picture(4, "night"), picture(5, "any")]
        let suite = UserDefaults(suiteName: UUID().uuidString)!
        let gallery = BackgroundGallery(
            defaults: suite, fetch: { list }, isDark: { darkness.value }
        )
        await gallery.refresh()
        return (gallery, darkness)
    }

    func test_by_day_only_day_pictures_show_each_once_a_round() async {
        let (gallery, _) = await gallery(dark: false)
        var seen: [Int] = []
        for _ in 0..<3 {
            seen.append(gallery.current!.id)
            gallery.advance()
        }
        XCTAssertEqual(Set(seen), [1, 2, 5])
    }

    func test_after_dusk_the_night_pictures_take_over() async {
        let (gallery, darkness) = await gallery(dark: false)
        darkness.value = true
        gallery.advance()
        var seen: Set<Int> = []
        for _ in 0..<3 {
            seen.insert(gallery.current!.id)
            gallery.advance()
        }
        XCTAssertEqual(seen, [3, 4, 5])
    }

    func test_a_picture_url_gets_its_size_from_the_app() {
        let url = BackgroundGallery.url(of: picture(9, "any"), pixels: 1920)
        XCTAssertEqual(
            url?.absoluteString,
            "https://images.unsplash.com/photo-9?w=1920&q=75&fm=jpg&fit=crop"
        )
    }
}

/// Darkness a test turns on and off.
final class DarkSwitch: @unchecked Sendable {
    var value: Bool
    init(_ value: Bool) { self.value = value }
}
