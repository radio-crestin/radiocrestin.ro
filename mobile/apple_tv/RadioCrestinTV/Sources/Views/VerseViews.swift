import SwiftUI

/// The Verse's text: the verse of the day in the middle of the playing
/// screen (`PlayerScreen`), once nothing has played and nothing has been
/// pressed for a while (`AmbientSettings.verseDelay`).
struct VerseText: View {
    let verse: DailyVerse
    /// The station on the verse's pane, which a click plays.
    let station: Station?

    var body: some View {
        ZStack {
            lines
                .id(verse.date)
                .transition(.opacity)
        }
        .animation(.easeInOut(duration: 0.8), value: verse)
        .accessibilityElement(children: .combine)
        .accessibilityLabel(accessibilityText)
    }

    private var lines: some View {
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
    }

    private var accessibilityText: String {
        let verse = "Versetul zilei: \(verse.text), \(verse.reference)"
        guard let station else { return verse }
        return "\(verse). Apasă pentru a asculta \(station.title)"
    }

    /// Smaller for a long verse, so it fits in a few lines.
    private var textSize: CGFloat {
        switch verse.text.count {
        case ..<120: 64
        case ..<220: 54
        default: 44
        }
    }
}

/// The Verse's picture and its photographer: the verse's own, any of the
/// gallery's, or the picture of the hour (`VerseBackground`).
@MainActor
struct VersePicture {
    let verse: DailyVerse?
    let background: VerseBackground
    /// The picture of the hour.
    let gallery: BackgroundGallery.Picture?
    /// The one shown with "any picture".
    let anyPicture: BackgroundGallery.Picture?

    private static let pixels = BackgroundGallery.screenPixels

    var url: URL? {
        if background == .versePicture,
           let url = verse?.imageURL.flatMap(URL.init(string:)) {
            return url
        }
        return shown.flatMap { BackgroundGallery.url(of: $0, pixels: Self.pixels) }
    }

    /// The photographer of a gallery picture; a verse's own has no credit.
    var credited: BackgroundGallery.Picture? {
        if background == .versePicture, verse?.imageURL != nil { return nil }
        return shown
    }

    private var shown: BackgroundGallery.Picture? {
        background == .anyPicture ? (anyPicture ?? gallery) : gallery
    }
}

/// The station played last, in the verse's lower left corner: its logo and
/// name on a pane of frosted glass, and what a click does, in the verse's
/// own small capitals. No song (the user: "make sure that the current
/// station doesn't display the metadata, and have a special nice ui"); it
/// was a white button, then the playing screen's block. Its glass grows
/// into the band's, its logo into the band's picture, when the station
/// plays (`PlayerScreen`).
struct VerseStation: View {
    let station: Station
    let playback: StationCard.Playback
    var glass: Namespace.ID? = nil

    private static let side: CGFloat = 104

    var body: some View {
        HStack(spacing: 26) {
            StationArtwork(
                station: station,
                cornerRadius: 16,
                targetSize: CGSize(width: Self.side, height: Self.side)
            )
            .frame(width: Self.side, height: Self.side)
            .matchedGlass(.artwork, in: glass)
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
        .background {
            GlassPane(cornerRadius: BandGlass.cornerRadius)
                .matchedGlass(.pane, in: glass)
        }
        .frame(maxWidth: 820, alignment: .leading)
        .accessibilityHidden(true)
    }

    private var action: String {
        HomeHeroText.playButton(kind: station.kind, playback: playback)
    }
}
