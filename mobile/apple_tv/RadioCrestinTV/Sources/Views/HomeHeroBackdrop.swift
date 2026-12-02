import CoreImage
import SwiftUI
import UIKit

/// The station's colours behind the hero: its picture blurred until no
/// shape of it is left, darkened, and fading out towards its lower edge.
///
/// One picture, made once for a station's picture and then only drawn
/// (see `HomeHeroBackdropPicture`). It was the picture itself under a
/// blur, a saturation, a gradient and a mask, which the GPU worked out
/// again at every frame of a scrolling page: on an Apple TV 4K of 2017,
/// 18 passes off screen a frame for it alone, and twice as many late
/// frames as without it (Instruments, Animation Hitches, 2026-12-03).
///
/// A new station's backdrop fades in over the last one's, which stays
/// until then, as its picture does in `ArtworkImage`.
struct HomeHeroBackdrop: View {
    /// The picture's URLs, in order of preference: those the station's
    /// card asks for, so the picture comes from memory.
    let urls: [URL]

    /// The backdrops on screen, the newest on top: one, or two while the
    /// newest fades in.
    @State private var layers: [UIImage]

    init(urls: [URL]) {
        self.urls = urls
        _layers = State(
            initialValue: HomeHeroBackdropPicture.cached(for: urls)
                .map { [$0] } ?? []
        )
    }

    var body: some View {
        Color.clear
            .overlay {
                ZStack {
                    ForEach(layers, id: \.objectId) { picture in
                        Image(uiImage: picture)
                            .resizable()
                            .transition(.opacity)
                    }
                }
            }
            .frame(height: HomeHeroBackdropPicture.height)
            .accessibilityHidden(true)
            .task(id: urls) {
                let artwork = await ArtworkLoader.shared.image(for: urls)
                let picture = await HomeHeroBackdropPicture.picture(
                    of: artwork, for: urls
                )
                guard !Task.isCancelled else { return }
                show(picture)
            }
    }

    private func show(_ picture: UIImage) {
        guard picture !== layers.last else { return }
        withAnimation(Self.fade) {
            layers.removeAll { $0 === picture }
            layers.append(picture)
        } completion: {
            // The backdrops under it no longer show.
            if let index = layers.firstIndex(where: { $0 === picture }),
               index > 0 {
                layers.removeFirst(index)
            }
        }
    }

    /// The app's content-change fade.
    private static let fade = Animation.easeInOut(duration: 0.25)
}

private extension UIImage {
    /// One id per picture object: the layers are told apart by it.
    var objectId: ObjectIdentifier { ObjectIdentifier(self) }
}

/// Draws the hero's backdrop from a station's picture, and keeps the
/// ones drawn.
enum HomeHeroBackdropPicture {
    /// How tall the backdrop is: the hero and 200 pt more, under the
    /// first row's title and the top of its cards. It ended with the
    /// hero at first, in a straight fade over the hero's lower half:
    /// the colour stopped in a line over the first row.
    static let height: CGFloat = HomeLayout.heroHeight + 200

    /// The blur's radius at the backdrop's size on screen. It was Now
    /// Playing's at first (60 pt). The hero shows a strip through the
    /// middle of the picture, eight times its size: a logo's letters
    /// stayed as streaks and bands across the screen.
    private static let blur: CGFloat = 170

    /// How much smaller than on screen the backdrop is drawn: a blur
    /// this wide shows nothing finer, over a sixteenth of the pixels.
    private static let scale: CGFloat = 4

    private static let cache: NSCache<NSString, UIImage> = {
        let cache = NSCache<NSString, UIImage>()
        cache.countLimit = 24
        return cache
    }()

    /// No colour management: the blur mixes the colours as they are
    /// stored, as the layers' blur did.
    private static let context = CIContext(
        options: [.workingColorSpace: NSNull()]
    )

    private static func key(_ urls: [URL]) -> NSString {
        urls.map(\.absoluteString).joined(separator: "\n") as NSString
    }

    /// The backdrop already drawn for these URLs, if any: a hero that
    /// comes back on screen shows it on its first frame.
    static func cached(for urls: [URL]) -> UIImage? {
        cache.object(forKey: key(urls))
    }

    /// The backdrop of `artwork`, the picture `urls` loaded (nil when
    /// none did: the dark the picture would stand on), drawn off the
    /// main thread.
    static func picture(of artwork: UIImage?, for urls: [URL]) async -> UIImage {
        if let known = cached(for: urls) { return known }
        let picture = await Task.detached(priority: .userInitiated) {
            drawn(from: artwork)
        }.value
        // Not one drawn without its picture: the picture may load later.
        if artwork != nil {
            cache.setObject(picture, forKey: key(urls))
        }
        return picture
    }

    /// The picture fills a strip as wide as the screen and as tall as
    /// the hero, is blurred there (the strip's edges repeated outwards,
    /// so they do not fade into a vignette), then stretched down to the
    /// backdrop's height, darkened, more under the text at the left, and
    /// faded out towards the lower edge.
    ///
    /// In 16 bits a colour, from the blur to the end. In 8, the dark
    /// colours of the lower part, multiplied by how little of them still
    /// shows there, were left with a handful of values each: on the
    /// television the fade showed as blotches and bands.
    static func drawn(from artwork: UIImage?) -> UIImage {
        let width = Int((HomeLayout.screenWidth / scale).rounded())
        let stripHeight = Int((HomeLayout.heroHeight / scale).rounded())
        let wholeHeight = Int((height / scale).rounded())
        let strip = CGSize(width: width, height: stripHeight)

        let opaque = UIGraphicsImageRendererFormat()
        opaque.scale = 1
        opaque.opaque = true
        let small = UIGraphicsImageRenderer(size: strip, format: opaque)
            .image { _ in
                UIColor(Theme.background).setFill()
                UIRectFill(CGRect(origin: .zero, size: strip))
                guard let artwork, artwork.size.width > 0,
                      artwork.size.height > 0
                else { return }
                let fill = max(
                    strip.width / artwork.size.width,
                    strip.height / artwork.size.height
                )
                let size = CGSize(
                    width: artwork.size.width * fill,
                    height: artwork.size.height * fill
                )
                artwork.draw(in: CGRect(
                    x: (strip.width - size.width) / 2,
                    y: (strip.height - size.height) / 2,
                    width: size.width, height: size.height
                ))
            }
        guard let space = CGColorSpace(name: CGColorSpace.extendedSRGB),
              let input = CIImage(image: small),
              let blurred = context.createCGImage(
                  input.clampedToExtent()
                      .applyingGaussianBlur(sigma: blur / scale)
                      .applyingFilter(
                          "CIColorControls",
                          parameters: [kCIInputSaturationKey: 1.25]
                      ),
                  from: input.extent,
                  format: .RGBAh,
                  colorSpace: space
              ),
              let canvas = CGContext(
                  data: nil,
                  width: width,
                  height: wholeHeight,
                  bitsPerComponent: 16,
                  bytesPerRow: 0,
                  space: space,
                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
                      | CGBitmapInfo.floatComponents.rawValue
                      | CGBitmapInfo.byteOrder16Little.rawValue
              )
        else { return small }

        // Core Graphics counts up from the lower edge.
        let top = CGPoint(x: 0, y: wholeHeight)
        canvas.interpolationQuality = .high
        canvas.draw(
            blurred, in: CGRect(x: 0, y: 0, width: width, height: wholeHeight)
        )
        // Darker under the text, on the left: a white logo's backdrop
        // comes to #333333 there.
        draw(
            [(0, 0.80), (1, 0.68)], in: canvas,
            from: .zero, to: CGPoint(x: width, y: 0), space: space
        )
        // Only where the fade is whole does the backdrop stay.
        canvas.setBlendMode(.destinationIn)
        draw(fade, in: canvas, from: top, to: .zero, space: space)
        return canvas.makeImage().map { UIImage(cgImage: $0) } ?? small
    }

    /// Whole over the hero's lines, then out along an S-curve
    /// (smoothstep) down to nothing at the backdrop's lower edge: a fade
    /// that starts and ends gently shows no edge at either end. Each
    /// stop is a place along the height and how much shows there.
    private static let fade: [(CGFloat, CGFloat)] = {
        let start: CGFloat = 0.4
        let steps = 8
        var stops: [(CGFloat, CGFloat)] = [(0, 1)]
        for step in 0...steps {
            let t = CGFloat(step) / CGFloat(steps)
            let eased = t * t * (3 - 2 * t)
            stops.append((start + (1 - start) * t, 1 - eased))
        }
        return stops
    }()

    /// Draws black along a line, as opaque at each stop as the stop says.
    private static func draw(
        _ stops: [(CGFloat, CGFloat)],
        in context: CGContext,
        from start: CGPoint,
        to end: CGPoint,
        space: CGColorSpace
    ) {
        let components: [CGFloat] = stops.flatMap { stop -> [CGFloat] in
            [0, 0, 0, stop.1]
        }
        guard let gradient = CGGradient(
            colorSpace: space,
            colorComponents: components,
            locations: stops.map(\.0),
            count: stops.count
        ) else { return }
        context.drawLinearGradient(
            gradient, start: start, end: end,
            options: [.drawsBeforeStartLocation, .drawsAfterEndLocation]
        )
    }
}
