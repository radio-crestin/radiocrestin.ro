import XCTest
@testable import RadioCrestinTV

/// The pictures of the season, 50 at a time: once every picture of the
/// hour in a batch has shown, the next batch, asked for and its first
/// picture loaded beforehand, takes over without a gap.
@MainActor
final class BackgroundGalleryBatchTests: XCTestCase {
    private func picture(_ id: Int, _ time: String = "day") -> BackgroundGallery.Picture {
        .init(id: id, url: "https://images.unsplash.com/photo-\(id)",
              description: "", photographer: "", timeOfDay: time)
    }

    private func gallery(
        _ server: BatchServer, dark: Bool = false
    ) -> (BackgroundGallery, Preloads) {
        let preloads = Preloads()
        let gallery = BackgroundGallery(
            defaults: UserDefaults(suiteName: UUID().uuidString)!,
            fetch: { try server.answer($0) },
            preload: { preloads.pictures.append($0) },
            isDark: { dark }, songCategories: { [] }
        )
        return (gallery, preloads)
    }

    /// Lets the gallery's background request finish.
    private func settle(until done: () -> Bool) async {
        for _ in 0..<200 where !done() {
            try? await Task.sleep(for: .milliseconds(5))
        }
    }

    private func walkSeason() -> BatchServer {
        BatchServer([
            .init(images: [picture(1), picture(2), picture(3), picture(4, "night")],
                  nextBatch: 1, seed: "2026120812"),
            .init(images: [picture(11), picture(12), picture(13)],
                  nextBatch: 0, seed: "2026120812"),
        ])
    }

    func test_asks_for_the_seasons_first_batch_then_the_next_in_its_order() async {
        let server = walkSeason()
        let (gallery, _) = gallery(server)

        await gallery.refresh()
        await settle { server.requests.count == 2 }

        XCTAssertEqual(server.requests, [
            .init(number: 0, seed: nil), .init(number: 1, seed: "2026120812"),
        ])
        XCTAssertTrue([1, 2, 3].contains(gallery.current!.id))
    }

    func test_after_every_picture_of_the_hour_the_next_batch_takes_over_from_its_preloaded_picture() async {
        let server = walkSeason()
        let (gallery, preloads) = gallery(server)
        await gallery.refresh()
        await settle { !preloads.pictures.isEmpty }

        var seen: Set<Int> = [gallery.current!.id]
        gallery.advance()
        seen.insert(gallery.current!.id)
        gallery.advance()
        seen.insert(gallery.current!.id)
        // The night picture of the batch does not hold the day ones back.
        XCTAssertEqual(seen, [1, 2, 3])
        gallery.advance()

        XCTAssertEqual(gallery.current, preloads.pictures.first)
        XCTAssertTrue([11, 12, 13].contains(gallery.current!.id))
    }

    func test_after_the_last_batch_a_new_walk_starts_in_the_order_of_the_hour() async {
        let server = walkSeason()
        let (gallery, preloads) = gallery(server)
        await gallery.refresh()
        await settle { preloads.pictures.count == 1 }
        for _ in 0..<3 { gallery.advance() }
        await settle { server.requests.count == 3 }

        XCTAssertEqual(server.requests.last, .init(number: 0, seed: nil))
    }

    func test_without_the_next_batch_the_pictures_go_on_and_it_is_asked_again() async {
        let server = walkSeason()
        let (gallery, preloads) = gallery(server)
        await gallery.refresh()
        server.failing = true
        await settle { server.requests.count == 2 }

        for _ in 0..<6 {
            gallery.advance()
            XCTAssertTrue([1, 2, 3].contains(gallery.current!.id))
        }
        server.failing = false
        await settle { !preloads.pictures.isEmpty }
        gallery.advance()

        XCTAssertEqual(server.requests.count, 3)
        XCTAssertTrue([11, 12, 13].contains(gallery.current!.id))
    }

    func test_the_saved_batch_shows_at_launch_without_the_api() async {
        let suite = UserDefaults(suiteName: UUID().uuidString)!
        let server = walkSeason()
        let first = BackgroundGallery(
            defaults: suite, fetch: { try server.answer($0) }, preload: { _ in },
            isDark: { false }, songCategories: { [] }
        )
        await first.refresh()

        server.failing = true
        let next = BackgroundGallery(
            defaults: suite, fetch: { try server.answer($0) }, preload: { _ in },
            isDark: { false }, songCategories: { [] }
        )
        await next.refresh()

        XCTAssertTrue([1, 2, 3].contains(next.current!.id))
    }

    func test_the_address_of_a_batch() {
        let walk = BackgroundGallery.address(of: .init(number: 2, seed: "2026120812"))
        XCTAssertEqual(
            walk?.absoluteString,
            "https://api.radiocrestin.ro/api/v1/background-images/?season=current&batch=2&seed=2026120812"
        )
        let start = BackgroundGallery.address(
            of: .init(), at: Date(timeIntervalSince1970: 1_765_190_000)
        )
        XCTAssertEqual(
            start?.absoluteString,
            "https://api.radiocrestin.ro/api/v1/background-images/?season=current&batch=0&timestamp=1765188000"
        )
    }

    func test_a_batch_decodes_as_the_backend_sends_it() throws {
        let batch = try JSONDecoder().decode(BackgroundGallery.Batch.self, from: Data("""
            {"images": [{"id": 1, "url": "u", "description": "", "photographer": "",
                         "source_url": "", "time_of_day": "night", "season": "winter",
                         "categories": ["craciun"]}],
             "season": "winter", "batch": 0, "next_batch": 1, "batches": 3,
             "total": 144, "seed": "2026120812"}
            """.utf8))
        XCTAssertEqual(batch.nextBatch, 1)
        XCTAssertEqual(batch.seed, "2026120812")
        XCTAssertEqual(batch.images.map(\.timeOfDay), ["night"])
    }

    /// The backend live before the batches sends every picture and no
    /// `next_batch`: the pictures still show, as one walk.
    func test_the_answer_of_a_backend_without_batches_still_decodes() throws {
        let batch = try JSONDecoder().decode(BackgroundGallery.Batch.self, from: Data("""
            {"images": [{"id": 1, "url": "u", "description": "", "photographer": "",
                         "source_url": "", "time_of_day": "day", "categories": []}]}
            """.utf8))
        XCTAssertEqual(batch.nextBatch, 0)
        XCTAssertNil(batch.seed)
        XCTAssertEqual(batch.images.count, 1)
    }
}

extension BackgroundGallery.Batch {
    /// A pool of one batch: the walk starts over after it.
    static func whole(_ images: [BackgroundGallery.Picture]) -> Self {
        .init(images: images, nextBatch: 0, seed: nil)
    }
}

/// The backend's batches by number, and the requests it got.
final class BatchServer: @unchecked Sendable {
    private let batches: [BackgroundGallery.Batch]
    var requests: [BackgroundGallery.BatchRequest] = []
    var failing = false

    init(_ batches: [BackgroundGallery.Batch]) { self.batches = batches }

    func answer(_ request: BackgroundGallery.BatchRequest) throws -> BackgroundGallery.Batch {
        requests.append(request)
        if failing { throw APIError.http(503) }
        return batches[request.number % batches.count]
    }
}

/// The pictures the gallery loaded ahead.
final class Preloads: @unchecked Sendable {
    var pictures: [BackgroundGallery.Picture] = []
}
