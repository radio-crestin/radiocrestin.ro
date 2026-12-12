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
        let window = try show(HeroHost(shown: shown, player: makePlayer()))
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
        let window = try show(HeroHost(shown: shown, player: makePlayer()))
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
        let window = try show(HeroHost(shown: shown, player: makePlayer()))
        _ = await settled(window)

        StationChange.cut {
            shown.station = station(2, logo: blue, song: "Doi", cover: cover)
        }
        let first = await frame(window)
        let later = await settled(window)

        XCTAssertTrue(isBlue(first, at: heroArtworkCenter))
        XCTAssertTrue(isBlue(later, at: heroArtworkCenter))
    }

    /// Nothing of the new station is in memory, and its logo's server never
    /// answers: the placeholder shows from the first frame, never the last
    /// station's picture (the user: "when i change the station the station
    /// thumbnail was not changed").
    func test_a_station_with_no_picture_in_memory_shows_the_placeholder_at_once() async throws {
        let (red, _) = try await preloadedLogos()
        let server = try SilentServer()
        let logo = try XCTUnwrap(URL(string: "http://127.0.0.1:\(server.port)/logo.png"))
        let shown = Shown(station(1, logo: red, song: "Unu"))
        let window = try show(HeroHost(shown: shown, player: makePlayer()))
        _ = await settled(window)
        XCTAssertEqual(color(of: snapshot(window), at: heroArtworkCenter), .red)

        StationChange.cut { shown.station = station(2, logo: logo, song: "Doi") }
        let first = await frame(window)
        let later = await settled(window)

        XCTAssertEqual(color(of: first, at: heroArtworkCenter), .placeholder)
        XCTAssertEqual(color(of: later, at: heroArtworkCenter), .placeholder)
    }

    /// The new station's logo, not in memory, loads after the change: the
    /// placeholder shows at once, then the logo replaces it as a cut, the
    /// change's own (the user: "the station thumbnail, very low latency").
    func test_a_picture_that_loads_after_the_change_replaces_the_placeholder_as_a_cut() async throws {
        let (red, _) = try await preloadedLogos()
        let blue = try picture(.blue)
        let shown = Shown(station(1, logo: red, song: "Unu"))
        let window = try show(HeroHost(shown: shown, player: makePlayer()))
        _ = await settled(window)

        StationChange.cut { shown.station = station(2, logo: blue, song: "Doi") }
        var seen: [ArtworkColor] = []
        for _ in 0..<20 {
            seen.append(color(of: snapshot(window), at: heroArtworkCenter))
            try await Task.sleep(for: .milliseconds(30))
        }
        let later = await settled(window)

        XCTAssertFalse(seen.contains(.red), "the last station's picture stayed: \(seen)")
        XCTAssertEqual(seen.first, .placeholder)
        XCTAssertFalse(seen.contains(.between), "it faded: \(seen)")
        XCTAssertEqual(color(of: later, at: heroArtworkCenter), .blue)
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

    /// The band's picture, in the screen's lower left corner.
    private var heroArtworkCenter: CGPoint {
        CGPoint(
            x: AmbientLayout.sideInset + AmbientLayout.artworkSide / 2,
            y: AmbientLayout.screenHeight - AmbientLayout.bottomInset - AmbientLayout.artworkSide / 2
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
        color(of: image, at: point) == .blue
    }

    /// What the pixel at `point` shows: a test logo, the placeholder's
    /// greys, or a blue picture fading in over them.
    private func color(of image: UIImage, at point: CGPoint) -> ArtworkColor {
        guard let cgImage = image.cgImage else { return .other }
        var pixel = [UInt8](repeating: 0, count: 4)
        pixel.withUnsafeMutableBytes { bytes in
            guard let context = CGContext(
                data: bytes.baseAddress, width: 1, height: 1, bitsPerComponent: 8,
                bytesPerRow: 4, space: CGColorSpaceCreateDeviceRGB(),
                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
            ) else { return }
            let scale = image.scale
            context.draw(cgImage, in: CGRect(
                x: -point.x * scale,
                y: -(image.size.height - point.y) * scale,
                width: CGFloat(cgImage.width), height: CGFloat(cgImage.height)
            ))
        }
        let (red, green, blue) = (Int(pixel[0]), Int(pixel[1]), Int(pixel[2]))
        if red > 200, green < 60, blue < 60 { return .red }
        if blue > 200, red < 60, green < 60 { return .blue }
        if abs(red - green) < 20, abs(green - blue) < 30, max(red, green, blue) < 180 {
            return .placeholder
        }
        if blue - red > 30, blue - green > 30 { return .between }
        return .other
    }
}

/// What a pixel of the artwork shows (`StationChangeCutTests.color`).
private enum ArtworkColor: Equatable {
    case red, blue, placeholder
    /// Part placeholder, part blue: a picture fading in.
    case between
    case other
}

/// The station on show, changed by the tests.
@MainActor
private final class Shown: ObservableObject {
    @Published var station: Station

    init(_ station: Station) {
        self.station = station
    }
}

/// The station page's band, where the page draws it.
private struct HeroHost: View {
    @ObservedObject var shown: Shown
    let player: AudioPlayer

    var body: some View {
        AmbientNowPlaying(station: shown.station, player: player, isStationPage: true)
            .padding(.leading, AmbientLayout.sideInset)
            .padding(.bottom, AmbientLayout.bottomInset)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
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
