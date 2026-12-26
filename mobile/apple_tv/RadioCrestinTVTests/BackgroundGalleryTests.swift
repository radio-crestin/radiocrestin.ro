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
            defaults: suite, fetch: { _ in .whole(list) }, preload: { _ in },
            isDark: { darkness.value }, songCategories: { [] }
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

    /// A picture copied to our CDN: the app sets its width, the API's
    /// format and quality stay.
    func test_a_cdn_picture_url_gets_its_width_and_keeps_its_format() {
        func cdn(_ address: String) -> BackgroundGallery.Picture {
            .init(id: 9, url: address, description: "", photographer: "", timeOfDay: "any")
        }
        let copied = cdn("https://cdn.radiocrestin.ro/background-images/ab12.jpg?w=1920&f=webp&q=80")

        XCTAssertEqual(
            BackgroundGallery.url(of: copied, pixels: 1280)?.absoluteString,
            "https://cdn.radiocrestin.ro/background-images/ab12.jpg?w=1280&f=webp&q=80"
        )
        XCTAssertEqual(
            BackgroundGallery.url(of: copied, pixels: 5120)?.absoluteString,
            "https://cdn.radiocrestin.ro/background-images/ab12.jpg?w=3840&f=webp&q=80",
            "never wider than the CDN makes"
        )
        XCTAssertEqual(
            BackgroundGallery.url(of: cdn("https://cdn.radiocrestin.ro/background-images/ab12.jpg"),
                                  pixels: 1920)?.absoluteString,
            "https://cdn.radiocrestin.ro/background-images/ab12.jpg?w=1920"
        )
    }
}

/// The pictures of the song heard's moods come up more often; every
/// picture keeps a chance, and without a shared mood nothing changes.
@MainActor
final class BackgroundGalleryWeightingTests: XCTestCase {
    private func picture(
        _ id: Int, _ categories: [String]? = nil, time: String = "any"
    ) -> BackgroundGallery.Picture {
        .init(id: id, url: "https://images.unsplash.com/photo-\(id)",
              description: "", photographer: "", timeOfDay: time,
              categories: categories)
    }

    private let snowy: [BackgroundGallery.Picture] = [
        .init(id: 1, url: "1", description: "", photographer: "",
              categories: ["craciun"]),
        .init(id: 2, url: "2", description: "", photographer: "",
              categories: ["natura"]),
        .init(id: 3, url: "3", description: "", photographer: ""),
        .init(id: 4, url: "4", description: "", photographer: "",
              categories: []),
    ]

    /// How often each picture comes up in `draws` seeded draws.
    private func shares(
        _ pictures: [BackgroundGallery.Picture],
        song: Set<String>,
        after shown: BackgroundGallery.Picture? = nil,
        draws: Int = 20_000
    ) -> [Int: Double] {
        var rng = SeededGenerator(seed: 42)
        var counts: [Int: Int] = [:]
        for _ in 0..<draws {
            let picked = BackgroundGallery.weightedPick(
                from: pictures, songCategories: song, after: shown,
                roll: { Int.random(in: 0..<$0, using: &rng) }
            )
            counts[picked?.id ?? 0, default: 0] += 1
        }
        return counts.mapValues { Double($0) / Double(draws) }
    }

    func test_the_moods_decode_and_older_payloads_still_do() throws {
        let song = try JSONDecoder().decode(Song.self, from: Data("""
            {"id": 1, "name": "O, ce veste", "categories": ["craciun"]}
            """.utf8))
        XCTAssertEqual(song.categories, ["craciun"])
        let older = try JSONDecoder().decode(Song.self, from: Data("""
            {"id": 1, "name": "O, ce veste"}
            """.utf8))
        XCTAssertEqual(older.categories, [])

        let pictures = try JSONDecoder().decode(
            [BackgroundGallery.Picture].self, from: Data("""
            [{"id": 1, "url": "u", "description": "", "photographer": "",
              "time_of_day": "day", "categories": ["natura"]},
             {"id": 2, "url": "v", "description": "", "photographer": ""}]
            """.utf8))
        XCTAssertEqual(pictures.map(\.categories), [["natura"], nil])
    }

    func test_the_heard_station_song_sets_the_moods() {
        let song = Song(id: 2, name: "Colind", thumbnailUrl: nil, artist: nil,
                        categories: ["craciun"])
        let station = Station(
            id: 1, slug: "s", title: "S", order: 0, thumbnailUrl: nil,
            totalListeners: nil, stationStreams: [], uptime: nil,
            nowPlaying: NowPlaying(id: 1, timestamp: nil, song: song),
            reviewsStats: nil, stationType: nil, playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
        HeardSongCategories.shared.update(from: station)
        XCTAssertEqual(HeardSongCategories.shared.categories, ["craciun"])
        HeardSongCategories.shared.update(from: nil)
        XCTAssertEqual(HeardSongCategories.shared.categories, [])
    }

    func test_weight_is_one_plus_four_per_shared_category() {
        let song: Set<String> = ["craciun", "lauda"]
        XCTAssertEqual(BackgroundGallery.weight(of: picture(1), songCategories: song), 1)
        XCTAssertEqual(
            BackgroundGallery.weight(of: picture(1, ["craciun"]), songCategories: song), 5)
        XCTAssertEqual(
            BackgroundGallery.weight(
                of: picture(1, ["craciun", "lauda", "cer"]), songCategories: song),
            9)
    }

    func test_a_picture_of_the_songs_mood_comes_up_five_times_as_often() {
        let shares = shares(snowy, song: ["craciun"])
        // Weights 5, 1, 1, 1: 5/8 for the snowy picture, 1/8 for each other.
        XCTAssertEqual(shares[1]!, 0.625, accuracy: 0.02)
        for other in [2, 3, 4] {
            XCTAssertEqual(shares[other]!, 0.125, accuracy: 0.02)
        }
    }

    func test_the_picture_on_screen_never_comes_again_at_once() {
        let pictures = snowy + [picture(5, ["craciun"])]
        let shares = shares(pictures, song: ["craciun"], after: pictures[0])
        XCTAssertNil(shares[1])
        // Weights 1, 1, 1, 5 for the pictures but the one on screen.
        XCTAssertEqual(shares[5]!, 0.625, accuracy: 0.02)
    }

    func test_with_the_only_picture_of_the_mood_on_screen_the_order_goes_on() {
        XCTAssertNil(BackgroundGallery.weightedPick(
            from: snowy, songCategories: ["craciun"], after: snowy[0],
            roll: { _ in 0 }))
    }

    func test_no_draw_without_song_categories_or_a_shared_one() {
        XCTAssertNil(BackgroundGallery.weightedPick(
            from: snowy, songCategories: [], after: nil, roll: { _ in 0 }))
        XCTAssertNil(BackgroundGallery.weightedPick(
            from: snowy, songCategories: ["pasti"], after: nil, roll: { _ in 0 }))
    }

    func test_the_gallery_draws_by_the_heard_song_within_the_hour() async {
        let list = [picture(1, ["craciun"], time: "night"),
                    picture(2, ["craciun"], time: "day"),
                    picture(3, time: "day"), picture(4, time: "day")]
        let heard = HeardMoods(["craciun"])
        var rng = SeededGenerator(seed: 7)
        let gallery = BackgroundGallery(
            defaults: UserDefaults(suiteName: UUID().uuidString)!,
            fetch: { _ in .whole(list) }, preload: { _ in }, isDark: { false },
            songCategories: { heard.value },
            roll: { Int.random(in: 0..<$0, using: &rng) }
        )
        await gallery.refresh()
        var seen: [Int: Int] = [:]
        var previous = gallery.current
        for _ in 0..<2_000 {
            gallery.advance()
            XCTAssertNotEqual(gallery.current, previous)
            previous = gallery.current
            seen[gallery.current!.id, default: 0] += 1
        }
        XCTAssertNil(seen[1], "a night picture showed by day")
        // Never twice in a row, the snowy picture follows each other one
        // 5 times in 6: 5/11 of the time, against 1/3 without the song.
        XCTAssertEqual(Double(seen[2]!) / 2_000, 5.0 / 11, accuracy: 0.03)
        XCTAssertGreaterThan(seen[3]!, 0)
        XCTAssertGreaterThan(seen[4]!, 0)
    }
}

/// The moods of the song a test plays.
final class HeardMoods: @unchecked Sendable {
    var value: Set<String>
    init(_ value: Set<String>) { self.value = value }
}

/// SplitMix64: the same numbers for the same seed, run after run.
struct SeededGenerator: RandomNumberGenerator {
    private var state: UInt64
    init(seed: UInt64) { state = seed }

    mutating func next() -> UInt64 {
        state &+= 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return z ^ (z >> 31)
    }
}

/// Darkness a test turns on and off.
final class DarkSwitch: @unchecked Sendable {
    var value: Bool
    init(_ value: Bool) { self.value = value }
}
