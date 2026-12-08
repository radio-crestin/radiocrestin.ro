import SwiftUI
import UIKit
import XCTest
@testable import RadioCrestinTV

/// Another station shows as a cut (`StationChange`): the first frame drawn
/// after the change is already the settled one, with the new station's
/// logo from memory. The views are drawn in a window of their own, and a
/// frame drawn 20 ms after a change is compared with the frame once all is
/// still: a fade would still show the last station there. A new song on the
/// same station still fades, which shows the comparison sees a fade.
@MainActor
final class StationChangeCutTests: XCTestCase {
    private var window: UIWindow?

    override func tearDown() async throws {
        window?.isHidden = true
        window = nil
        try await super.tearDown()
    }

    // MARK: - The home hero

    func test_the_hero_shows_another_station_whole_in_the_first_frame() async throws {
        let (red, blue) = try await preloadedLogos()
        let shown = Shown(station(1, logo: red, song: "Unu"))
        let window = try show(HeroHost(shown: shown))
        _ = await settled(window)

        StationChange.cut { shown.station = station(2, logo: blue, song: "Doi") }
        let first = await frame(window)
        let still = await settled(window)

        XCTAssertEqual(first.pngData(), still.pngData(), "a fade ran")
        XCTAssertTrue(isBlue(first, at: heroArtworkCenter), "the new logo, from memory")
    }

    /// A new song on the same station fades: the comparison sees a fade.
    func test_the_hero_fades_to_a_new_song_of_the_same_station() async throws {
        let (red, _) = try await preloadedLogos()
        let shown = Shown(station(1, logo: red, song: "Unu"))
        let window = try show(HeroHost(shown: shown))
        _ = await settled(window)

        shown.station = station(1, logo: red, song: "Doi")
        let first = await frame(window)
        let still = await settled(window)

        XCTAssertNotEqual(first.pngData(), still.pngData())
    }

    /// The song's picture does not come (its server never answers): the
    /// station's logo shows in its place from the first frame on.
    func test_the_logo_shows_until_the_song_picture_loads() async throws {
        let (red, blue) = try await preloadedLogos()
        let server = try SilentServer()
        let cover = try XCTUnwrap(URL(string: "http://127.0.0.1:\(server.port)/cover.png"))
        let shown = Shown(station(1, logo: red, song: "Unu"))
        let window = try show(HeroHost(shown: shown))
        _ = await settled(window)

        StationChange.cut {
            shown.station = station(2, logo: blue, song: "Doi", cover: cover)
        }
        let first = await frame(window)
        let later = await settled(window)

        XCTAssertTrue(isBlue(first, at: heroArtworkCenter))
        XCTAssertTrue(isBlue(later, at: heroArtworkCenter))
    }

    // MARK: - The now-playing card

    func test_the_now_playing_card_shows_another_station_whole_in_the_first_frame() async throws {
        let (red, blue) = try await preloadedLogos()
        let shown = Shown(station(1, logo: red, song: "Unu"))
        let window = try show(CardHost(shown: shown, player: makePlayer()))
        _ = await settled(window)

        StationChange.cut { shown.station = station(2, logo: blue, song: "Doi") }
        let first = await frame(window)
        let still = await settled(window)

        XCTAssertEqual(first.pngData(), still.pngData(), "a fade ran")
    }

    func test_the_now_playing_card_fades_to_a_new_song() async throws {
        let (red, _) = try await preloadedLogos()
        let shown = Shown(station(1, logo: red, song: "Unu"))
        let window = try show(CardHost(shown: shown, player: makePlayer()))
        _ = await settled(window)

        shown.station = station(1, logo: red, song: "Doi")
        let first = await frame(window)
        let still = await settled(window)

        XCTAssertNotEqual(first.pngData(), still.pngData())
    }

    // MARK: - Helpers

    private var heroArtworkCenter: CGPoint {
        CGPoint(
            x: HomeLayout.heroLeading + HomeLayout.heroArtworkSide / 2,
            y: HomeLayout.heroContentTop + HomeLayout.heroArtworkSide / 2
        )
    }

    private func makePlayer() -> AudioPlayer {
        let player = AudioPlayer(reportError: { _, _, _ in })
        addTeardownBlock { player.stop() }
        return player
    }

    /// A red and a blue logo, in memory as every station's is.
    private func preloadedLogos() async throws -> (URL, URL) {
        let red = try picture(.red)
        let blue = try picture(.blue)
        await ArtworkLoader.shared.preload(logos: [red, blue])
        XCTAssertNotNil(ArtworkLoader.shared.anyCachedImage(for: [red]))
        XCTAssertNotNil(ArtworkLoader.shared.anyCachedImage(for: [blue]))
        return (red, blue)
    }

    /// An opaque picture of one colour, in a file of its own.
    private func picture(_ color: UIColor) throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appending(path: "logo-\(UUID().uuidString).png")
        let data = UIGraphicsImageRenderer(size: CGSize(width: 64, height: 64))
            .pngData { context in
                color.setFill()
                context.fill(CGRect(x: 0, y: 0, width: 64, height: 64))
            }
        try data.write(to: url)
        addTeardownBlock { try? FileManager.default.removeItem(at: url) }
        return url
    }

    private func station(_ id: Int, logo: URL, song: String, cover: URL? = nil) -> Station {
        Station(
            id: id,
            slug: "s\(id)",
            title: "Postul \(id)",
            order: id,
            thumbnailUrl: logo.absoluteString,
            totalListeners: nil,
            stationStreams: [],
            uptime: Uptime(isUp: true, timestamp: nil),
            nowPlaying: NowPlaying(id: 1, timestamp: nil, song: Song(
                id: 1, name: song, thumbnailUrl: cover?.absoluteString, artist: nil
            )),
            reviewsStats: nil,
            stationType: nil,
            playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }

    /// `view` alone on screen, over the app.
    private func show(_ view: some View) throws -> UIWindow {
        let scene = try XCTUnwrap(
            UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
        )
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: HomeLayout.screenWidth, height: 1080)
        window.windowLevel = .alert + 1
        window.rootViewController = UIHostingController(rootView: view)
        window.isHidden = false
        self.window = window
        return window
    }

    /// The frame drawn 20 ms after a change: a fade has barely begun.
    private func frame(_ window: UIWindow) async -> UIImage {
        try? await Task.sleep(for: .milliseconds(20))
        return snapshot(window)
    }

    /// The window once nothing moves: two frames 0.3 s apart alike.
    private func settled(_ window: UIWindow) async -> UIImage {
        var last = snapshot(window)
        for _ in 0..<15 {
            try? await Task.sleep(for: .milliseconds(300))
            let next = snapshot(window)
            if next.pngData() == last.pngData() { return next }
            last = next
        }
        return last
    }

    private func snapshot(_ window: UIWindow) -> UIImage {
        UIGraphicsImageRenderer(bounds: window.bounds).image { _ in
            _ = window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
        }
    }

    private func isBlue(_ image: UIImage, at point: CGPoint) -> Bool {
        guard let cgImage = image.cgImage else { return false }
        var pixel = [UInt8](repeating: 0, count: 4)
        let drawn = pixel.withUnsafeMutableBytes { bytes -> Bool in
            guard let context = CGContext(
                data: bytes.baseAddress, width: 1, height: 1, bitsPerComponent: 8,
                bytesPerRow: 4, space: CGColorSpaceCreateDeviceRGB(),
                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
            ) else { return false }
            let scale = image.scale
            context.draw(cgImage, in: CGRect(
                x: -point.x * scale,
                y: -(image.size.height - point.y) * scale,
                width: CGFloat(cgImage.width), height: CGFloat(cgImage.height)
            ))
            return true
        }
        return drawn && pixel[2] > 200 && pixel[0] < 60 && pixel[1] < 60
    }
}

/// The station on show, changed by the tests.
@MainActor
private final class Shown: ObservableObject {
    @Published var station: Station

    init(_ station: Station) {
        self.station = station
    }
}

private struct HeroHost: View {
    @ObservedObject var shown: Shown

    var body: some View {
        HomeHero(
            station: shown.station,
            playback: .notCurrent,
            isConnecting: false,
            wasHeardLast: false,
            isFavorite: false
        )
        .background(Color.black)
    }
}

private struct CardHost: View {
    @ObservedObject var shown: Shown
    let player: AudioPlayer

    var body: some View {
        NowPlayingRow(station: shown.station, player: player, action: {})
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Color.black)
    }
}
