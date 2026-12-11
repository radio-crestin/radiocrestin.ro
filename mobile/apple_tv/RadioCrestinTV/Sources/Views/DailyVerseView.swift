import SwiftUI

/// The verse of the day over a picture: the resting home screen shows it
/// once nothing has played and nothing has been pressed for a while
/// (`AmbientSettings.verseDelay`).
struct DailyVerseView: View {
    let verse: DailyVerse
    @ObservedObject var gallery: BackgroundGallery
    let background: VerseBackground
    /// The station played last, in the lower left corner: a click plays it
    /// (`VerseStationButton`).
    var station: Station? = nil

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
                        VerseStationButton(station: station)
                    }
                    Spacer()
                    PictureCredit(picture: credited)
                }
            }
            .padding(.horizontal, 80)
            .padding(.vertical, 60)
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

/// The station played last, in the verse's lower left corner (the user:
/// "on the Bible verse, display in the bottom left corner a way to open
/// the last played station and that to be focused, on tap it will start
/// its playback"). Drawn as tvOS draws the button in focus, white and
/// lifted: the resting screen's focus stays on its catcher, which only a
/// click on the verse turns into this station starting, its page shown
/// (`RootView.wakeFromScreensaver`); any other press or swipe only wakes
/// the screen, as before.
struct VerseStationButton: View {
    let station: Station

    private static let side: CGFloat = 88

    var body: some View {
        HStack(spacing: 20) {
            StationArtwork(
                station: station,
                cornerRadius: 12,
                targetSize: CGSize(width: Self.side, height: Self.side)
            )
            .frame(width: Self.side, height: Self.side)
            VStack(alignment: .leading, spacing: 4) {
                Label(HomeHeroText.playButton(kind: station.kind, playback: .notCurrent),
                      systemImage: "play.fill")
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(.black.opacity(0.6))
                Text(station.title)
                    .font(.system(size: 30, weight: .bold))
                    .foregroundStyle(.black)
                    .lineLimit(1)
            }
        }
        .padding(14)
        .padding(.trailing, 14)
        .background(.white, in: RoundedRectangle(cornerRadius: 22, style: .continuous))
        // Lifted, as a focused button.
        .scaleEffect(1.05, anchor: .bottomLeading)
        .shadow(color: .black.opacity(0.45), radius: 24, y: 14)
        .frame(maxWidth: 760, alignment: .leading)
        .accessibilityHidden(true)
    }
}
