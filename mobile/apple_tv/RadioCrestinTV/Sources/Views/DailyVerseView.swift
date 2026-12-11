import SwiftUI

/// The verse of the day over a picture: the resting home screen shows it
/// once nothing has played and nothing has been pressed for a while
/// (`AmbientSettings.verseDelay`).
struct DailyVerseView: View {
    let verse: DailyVerse
    @ObservedObject var gallery: BackgroundGallery
    let background: VerseBackground
    /// The station played last, in the lower left corner: a click plays it
    /// (`RootView.wakeFromScreensaver`).
    var station: Station? = nil
    /// Whether it is the paused station: a click then plays it again.
    var stationPlayback: StationCard.Playback = .notCurrent

    /// The picture shown for `.anyPicture`, changed as the gallery turns.
    @State private var anyPicture: BackgroundGallery.Picture?

    private static let pixels = BackgroundGallery.screenPixels

    var body: some View {
        ZStack {
            Theme.background
            picture
            // The text sits in the middle: the whole picture is dimmed,
            // more at the centre than at the edges.
            RadialGradient(
                colors: [.black.opacity(0.62), .black.opacity(0.38)],
                center: .center, startRadius: 0, endRadius: 1100
            )
            // The verse in the middle of the room between the clock and
            // the picture's credit.
            VStack(spacing: 0) {
                HStack {
                    Spacer()
                    AmbientClock()
                }
                verseBlock
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                HStack(alignment: .bottom) {
                    if let station {
                        VerseStation(station: station, playback: stationPlayback)
                            .layoutPriority(1)
                    }
                    Spacer(minLength: Theme.Spacing.xxl)
                    PictureCredit(picture: credited)
                        .fixedSize()
                }
            }
            .padding(.horizontal, AmbientLayout.sideInset)
            .padding(.top, 60)
            .padding(.bottom, AmbientLayout.bottomInset)
        }
        .brandInCorner()
        .ignoresSafeArea()
        .animation(.easeInOut(duration: 0.8), value: verse)
        .onAppear { anyPicture = gallery.anyPicture() }
        .onChange(of: gallery.current) { _, _ in
            anyPicture = gallery.anyPicture(other: anyPicture)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel(accessibilityText)
    }

    private var accessibilityText: String {
        let verse = "Versetul zilei: \(verse.text), \(verse.reference)"
        guard let station else { return verse }
        return "\(verse). Apasă pentru a asculta \(station.title)"
    }

    private var verseBlock: some View {
        VStack(spacing: Theme.Spacing.xl) {
            Text("VERSETUL ZILEI")
                .font(.system(size: 22, weight: .bold))
                .tracking(4)
                .foregroundStyle(.white.opacity(0.75))
            Text("„\(verse.text)”")
                .font(.system(size: textSize, weight: .medium, design: .serif))
                .foregroundStyle(.white)
                .multilineTextAlignment(.center)
                .lineSpacing(10)
                .minimumScaleFactor(0.6)
                .frame(maxWidth: 1400)
            Text(verse.reference)
                .font(.system(size: 32, weight: .semibold))
                .foregroundStyle(Theme.primaryBright)
        }
        .shadow(color: .black.opacity(0.5), radius: 16)
        .padding(.horizontal, 80)
        .id(verse.date)
        .transition(.opacity)
    }

    /// Smaller for a long verse, so it fits in a few lines.
    private var textSize: CGFloat {
        switch verse.text.count {
        case ..<120: 64
        case ..<220: 54
        default: 44
        }
    }

    @ViewBuilder
    private var picture: some View {
        if background == .versePicture,
           let url = verse.imageURL.flatMap(URL.init(string:)) {
            ArtworkImage(urls: [url], fade: .easeInOut(duration: 1.6))
        } else if let shown = shownPicture,
                  let url = BackgroundGallery.url(of: shown, pixels: Self.pixels) {
            ArtworkImage(urls: [url], fade: .easeInOut(duration: 1.6))
        }
    }

    private var shownPicture: BackgroundGallery.Picture? {
        background == .anyPicture ? (anyPicture ?? gallery.current) : gallery.current
    }

    /// The photographer of a gallery picture; a verse's own has no credit.
    private var credited: BackgroundGallery.Picture? {
        if background == .versePicture, verse.imageURL != nil { return nil }
        return shownPicture
    }
}

/// The station played last, in the verse's lower left corner: its logo and
/// name on a pane of frosted glass, and what a click does, in the verse's
/// own small capitals. No song (the user: "make sure that the current
/// station doesn't display the metadata, and have a special nice ui"); it
/// was a white button, then the playing screen's block.
struct VerseStation: View {
    let station: Station
    let playback: StationCard.Playback

    private static let side: CGFloat = 104
    private static let corner: CGFloat = 30

    var body: some View {
        HStack(spacing: 26) {
            StationArtwork(
                station: station,
                cornerRadius: 16,
                targetSize: CGSize(width: Self.side, height: Self.side)
            )
            .frame(width: Self.side, height: Self.side)
            .shadow(color: .black.opacity(0.35), radius: 12, y: 6)
            VStack(alignment: .leading, spacing: 8) {
                Label(action.uppercased(), systemImage: "play.fill")
                    .font(.system(size: 20, weight: .bold))
                    .tracking(3)
                    .foregroundStyle(.white.opacity(0.72))
                Text(station.title)
                    .font(.system(size: 38, weight: .bold))
                    .foregroundStyle(.white)
                    .lineLimit(1)
            }
            .padding(.trailing, 22)
        }
        .padding(14)
        .background(.ultraThinMaterial, in: pane)
        .overlay(pane.strokeBorder(.white.opacity(0.18), lineWidth: 1.5))
        .environment(\.colorScheme, .dark)
        .frame(maxWidth: 820, alignment: .leading)
        .accessibilityHidden(true)
    }

    private var action: String {
        HomeHeroText.playButton(kind: station.kind, playback: playback)
    }

    private var pane: RoundedRectangle {
        RoundedRectangle(cornerRadius: Self.corner, style: .continuous)
    }
}
