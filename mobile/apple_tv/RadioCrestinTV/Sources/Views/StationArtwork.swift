import SwiftUI

/// Reusable artwork loader that tries `now_playing.song.thumbnail_url`
/// first, falls back to `station.thumbnail_url`, and finally renders a
/// branded placeholder if both fail. Mirrors the Flutter
/// `Station.displayThumbnail` behavior.
///
/// Pictures are asked of the CDN at the slot's size in pixels (see
/// `ArtworkURL`) and come through `ArtworkLoader`, which keeps them in
/// memory: a card scrolled back into view shows its picture on the first
/// frame.
struct StationArtwork: View {
    let station: Station
    let cornerRadius: CGFloat
    /// Optional fixed size. When nil, the artwork stretches to fill
    /// whatever frame its parent gives it (e.g. an .aspectRatio(1)
    /// modifier on a station's card).
    var targetSize: CGSize? = nil
    /// How much larger than its slot the artwork is drawn when focused,
    /// e.g. the lift of a focused card: the picture is asked for at that
    /// size, so it stays sharp while focused.
    var focusScale: CGFloat = 1
    /// The width, in points, the picture is asked of the CDN at, when not
    /// the slot's own. A view that shows the picture another view shows
    /// (the home hero, a card's) asks at that view's width and gets it
    /// from memory, instead of a second download at its own size.
    var requestWidth: CGFloat? = nil
    /// The station's logo, not its song's picture: the band leading with
    /// the station (`StationAnnouncement`), the logo's badge on the song's
    /// picture.
    var showsLogo = false

    @Environment(\.displayScale) private var displayScale

    /// Whether the placeholder shows its radio sign (see `signDelay`).
    @State private var showsSign = false

    var body: some View {
        // The placeholder owns the slot's size: the fixed `targetSize`,
        // or (when nil, both dimensions unspecified) whatever the parent
        // proposes, e.g. an .aspectRatio(1) on a station's card. The remote
        // picture hangs in an overlay, so its own aspect ratio can never
        // resize the slot, and one clip shape crops both layers.
        placeholder
            .frame(width: targetSize?.width, height: targetSize?.height)
            .overlay {
                // The slot's laid-out width picks the size asked of the CDN.
                GeometryReader { geometry in
                    ArtworkImage(
                        urls: showsLogo
                            ? Self.standIns(for: station, scale: displayScale)
                            : Self.urls(
                                for: station,
                                width: (requestWidth ?? geometry.size.width)
                                    * focusScale,
                                scale: displayScale
                            ),
                        standIns: Self.standIns(for: station, scale: displayScale),
                        station: station.id
                    )
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: cornerRadius))
            .task {
                try? await Task.sleep(for: Self.signDelay)
                guard !Task.isCancelled else { return }
                showsSign = true
            }
    }

    /// How long the placeholder stays plain before it shows its radio
    /// sign. A picture is usually there within a few tenths of a second:
    /// the sign came and went under it at every station, which read as
    /// a wrong picture flashing. It now tells only what it is for, a
    /// station whose picture does not come.
    private static let signDelay: Duration = .seconds(1)

    /// The picture URLs, in order of preference, that the artwork of
    /// `station` asks for in a slot `width` points wide. A view that wants
    /// the same picture (Now Playing's backdrop) asks for these too and
    /// gets it from memory.
    static func urls(
        for station: Station,
        width: CGFloat,
        scale: CGFloat
    ) -> [URL] {
        ArtworkURL.sized(
            station.displayThumbnailURLs,
            points: width,
            scale: scale
        )
    }

    /// The station's logo at the size the hero and the cards ask for it,
    /// which every station's is kept in memory at (`StationLogos`): it
    /// shows in any slot of the station until the slot's own picture loads.
    static func logoURL(for station: Station, scale: CGFloat) -> URL? {
        guard let logo = station.thumbnailUrl.flatMap(URL.init(string:)) else { return nil }
        return ArtworkURL.sized(logo, pixels: HomeLayout.tilePictureWidth * scale)
    }

    /// `logoURL` as the stand-ins of an `ArtworkImage`.
    static func standIns(for station: Station, scale: CGFloat) -> [URL] {
        logoURL(for: station, scale: scale).map { [$0] } ?? []
    }

    private var placeholder: some View {
        ZStack {
            LinearGradient(
                colors: [Theme.surfaceVariant, Theme.surface],
                startPoint: .topLeading, endPoint: .bottomTrailing
            )
            // Falls back to a sensible icon size when the artwork is
            // sized by its parent (no explicit targetSize).
            Image(systemName: "radio.fill")
                .font(.system(size: (targetSize?.width ?? 280) * 0.35))
                .foregroundStyle(Theme.textTertiary)
                .opacity(showsSign ? 1 : 0)
                .animation(.easeInOut(duration: 0.25), value: showsSign)
        }
        // Decorative, like the picture over it: VoiceOver read it as
        // "Radio With Antenna, Filled" next to Now Playing's title.
        .accessibilityHidden(true)
    }
}

/// A picture scaled to cover the slot its parent proposes and cropped to
/// it, whatever the picture's own proportions.
///
/// `image.resizable().aspectRatio(contentMode: .fill)` on its own reports
/// the *scaled* size: a 16:9 song cover proposed a 300×300 slot answers
/// 533×300, so a `ZStack` or `.aspectRatio(1)` around it grows and a grid
/// card widens into its neighbour. Here a `Color.clear` takes exactly the
/// proposed size, the picture hangs in its overlay (which never changes
/// the size of the view it decorates), and `clipped()` crops the overflow
/// at the clear view's bounds.
struct AspectFillImage: View {
    let image: Image

    var body: some View {
        Color.clear
            .overlay {
                image
                    .resizable()
                    .aspectRatio(contentMode: .fill)
            }
            .clipped()
    }
}
