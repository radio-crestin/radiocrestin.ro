import SwiftUI

/// The top of the home screen's page: the station that plays (see
/// `HomeHeroStation`), shown large, with what its card has no room for
/// (the artist, the listeners) over a blur of its picture. It scrolls
/// away with the page.
///
/// It only draws. Its buttons (play, previous / next, favorite, the
/// full player) stand over it in `HomeChrome`, under its lines: where it
/// is in the page, nothing can take focus (see `HomeView`).
struct HomeHero: View {
    let station: Station
    let playback: StationCard.Playback
    /// The station is the current one and its audio is on its way.
    let isConnecting: Bool
    /// Nothing plays, and the station is the one played last.
    let wasHeardLast: Bool
    let isFavorite: Bool
    /// The playlist's item that plays, which the title names.
    var itemTitle: String? = nil
    /// A video plays behind the screen (`VideoBackdrop`): no blurred
    /// artwork over it.
    var showsVideo = false
    /// The line under the title is a button over the hero (`HomeChrome`):
    /// a playlist's, which opens its items. Its room stays.
    var subtitleIsButton = false
    /// The station's audio is on its way: its song's lines as a skeleton.
    var isLoading = false

    var body: some View {
        details
            .frame(maxWidth: .infinity, alignment: .topLeading)
            .frame(height: HomeLayout.heroHeight, alignment: .top)
            // Taller than the hero: it goes on under the first row, which
            // the page draws over it. It asks for the picture the
            // station's card shows, so it comes from memory.
            // One element: VoiceOver reads the station as a whole.
            .accessibilityElement(children: .combine)
            // Another station shows whole in one frame; its song fades.
            .cutsOnStationChange(station.id)
    }

    // MARK: - Details

    /// The station's picture, then its lines.
    ///
    /// The picture is the same view from one station to the next. The new
    /// station's replaces the last one's in the frame its lines change, as
    /// a cut: its logo, which every station's is kept in memory
    /// (`StationLogos`), until its song's picture has loaded
    /// (`ArtworkImage`). It was replaced with the lines at first, one view
    /// fading out as the other faded in: halfway both were half clear, the
    /// tile turned grey for a moment, and the placeholder's radio sign
    /// showed through the logo for as long as the fade.
    private var details: some View {
        HStack(alignment: .top, spacing: HomeLayout.heroGap) {
            StationArtwork(
                station: station,
                cornerRadius: 28,
                targetSize: CGSize(
                    width: HomeLayout.heroArtworkSide,
                    height: HomeLayout.heroArtworkSide
                ),
                requestWidth: HomeLayout.tilePictureWidth
            )
            .shadow(color: .black.opacity(0.6), radius: 32, x: 0, y: 12)

            lines
                // A new station's lines replace the last one's at once, in
                // the same places: no fade of one over the other, which
                // read as a slow, shifting change. Its own song still fades
                // from one to the next.
                .id(station.id)
            .padding(.top, HomeLayout.heroLinesInset)
            Spacer(minLength: 0)
        }
        .padding(.leading, HomeLayout.heroLeading)
        .padding(.top, HomeLayout.heroContentTop)
    }

    /// As on the player: the station's line (its name, large, always,
    /// listeners, rating, and whether it loads or is paused), the artist
    /// (the user: "show the artist ABOVE the song title"), then the song in
    /// one line that slides when long. Without a song or an artist their
    /// lines stay blank, in their places (the user: "in the player page,
    /// make the station bigger, with minimal layout shift").
    private var lines: some View {
        VStack(alignment: .leading, spacing: 0) {
            StationInfoLine(station: station, size: 24, nameSize: Self.nameSize)
                .frame(height: Self.statusHeight, alignment: .leading)
            SkeletonLine(isBlank: subtitle.isEmpty, isLoading: isLoading,
                         bar: CGSize(width: 240, height: 20)) {
                Text(subtitle)
                    .font(.system(size: Self.songSize))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(1)
                    .contentTransition(.opacity)
                    .opacity(subtitleIsButton ? 0 : 1)
            }
            .frame(height: Self.songHeight, alignment: .leading)
            .padding(.top, Self.subtitleGap)
            SkeletonLine(isBlank: title.isEmpty, isLoading: isLoading,
                         bar: CGSize(width: 380, height: 34)) {
                MarqueeText(text: title.isEmpty ? " " : title,
                            font: .system(size: Self.titleSize, weight: .heavy))
                    .foregroundStyle(Theme.textPrimary)
            }
            .frame(height: Self.titleHeight, alignment: .leading)
            .padding(.top, Self.titleGap)
        }
        .frame(width: HomeLayout.heroLinesWidth, alignment: .leading)
        // Readable over a bright picture or video.
        .shadow(color: .black.opacity(0.6), radius: 10, y: 2)
        .animation(Self.songChange, value: title)
    }

    private var title: String { itemTitle ?? HomeHeroText.title(station) }

    private var subtitle: String { HomeHeroText.subtitle(station) }

    /// The app's content-change fade.
    private static let songChange: Animation = .easeInOut(duration: 0.25)

    static let titleGap: CGFloat = 8
    /// Between the station's line and the artist's.
    static let subtitleGap: CGFloat = 6
    /// The station's name, over the song's (56).
    private static let nameSize: CGFloat = 40
    static let statusHeight = lineHeight(nameSize, .bold) + 6

    private static let titleSize: CGFloat = 56

    // A line's height at its full size, kept when the line is empty or
    // its text is set smaller to fit.
    static let titleHeight = lineHeight(titleSize, .heavy)
    static let songHeight = lineHeight(songSize, .regular)
    static let songSize: CGFloat = 31

    /// The lines' height, from the station's line to the song's: the
    /// buttons stand in the middle of the room under them.
    static let linesHeight = statusHeight + subtitleGap + songHeight + titleGap + titleHeight

    private static func lineHeight(
        _ size: CGFloat,
        _ weight: UIFont.Weight
    ) -> CGFloat {
        UIFont.systemFont(ofSize: size, weight: weight).lineHeight.rounded(.up)
    }
}

/// The hero's lines, in words.
enum HomeHeroText {
    /// The line over the station's name: whether it plays here, and
    /// whether it is a favorite. "SE AUDE ACUM · POST FAVORIT".
    ///
    /// - Parameters:
    ///   - isConnecting: the station is the current one and its audio is
    ///     on its way. A station now starts from this screen, so the line
    ///     is what tells a press was taken before the sound comes.
    ///   - wasHeardLast: nothing plays, and the station is the one played
    ///     last. The line tells why the hero shows it at launch.
    static func status(
        kind: StationKind,
        playback: StationCard.Playback,
        isConnecting: Bool = false,
        wasHeardLast: Bool = false,
        isFavorite: Bool
    ) -> String {
        let state: String
        switch (playback, kind) {
        case (.playing, _) where isConnecting: state = "SE CONECTEAZĂ"
        case (.playing, _): state = "SE AUDE ACUM"
        case (.paused, _): state = "ÎN PAUZĂ"
        case (.notCurrent, .tv) where wasHeardLast:
            state = "VĂZUT ULTIMA DATĂ"
        case (.notCurrent, _) where wasHeardLast:
            state = "ASCULTAT ULTIMA DATĂ"
        case (.notCurrent, .radio): state = "ÎN DIRECT"
        case (.notCurrent, .tv): state = "TV ÎN DIRECT"
        case (.notCurrent, .playlist): state = "LISTĂ DE REDARE"
        }
        return isFavorite ? "\(state) · POST FAVORIT" : state
    }

    /// The name of the hero's play button: what it does to the station
    /// now.
    static func playButton(
        kind: StationKind,
        playback: StationCard.Playback
    ) -> String {
        switch playback {
        case .notCurrent: kind == .radio ? "Ascultă" : "Redă"
        case .playing: "Pauză"
        case .paused: "Reia"
        }
    }

    /// Whether that button shows the pause sign: for the station that
    /// plays, whatever its kind (all of them play on this screen).
    static func playButtonPauses(
        kind: StationKind,
        playback: StationCard.Playback
    ) -> Bool {
        playback == .playing
    }

    /// What a press on the station's card does, as `StationPress` has
    /// it: every station plays where the listener is. The card's hint for
    /// VoiceOver. The hero said it too, in a line under
    /// the listeners, until it got buttons of its own (`HomeChrome`).
    static func press(
        kind: StationKind,
        playback: StationCard.Playback
    ) -> String {
        switch playback {
        case .notCurrent: kind == .radio ? "Apasă pentru a asculta" : "Apasă pentru a reda"
        case .paused: "Apasă pentru a relua"
        case .playing: "Se redă"
        }
    }

    /// The title line: a radio's song on air; nothing without one, nor for
    /// a TV or playlist station (a playlist's item that plays comes in its
    /// place): the station's name, large, over it says which.
    static func title(_ station: Station) -> String {
        station.kind == .radio ? station.songTitle : ""
    }

    /// A playlist's item plays: it has a length to move through, on a
    /// scrubber between the hero's lines and its buttons.
    static func hasScrubber(_ station: Station, isCurrent: Bool, playsItem: Bool) -> Bool {
        station.kind == .playlist && isCurrent && playsItem
    }

    /// Over the title: a radio's artist, blank without one (the line keeps
    /// its room, so nothing moves when a song comes or goes); what a TV or
    /// playlist station is.
    static func subtitle(_ station: Station) -> String {
        station.kind == .radio ? station.songArtist : station.cardSubtitle
    }

    /// What the station plays: a radio's song with its artist ("Psalmul
    /// 23 · Corul Speranța"), a TV or playlist station's own label. Empty
    /// when a radio reports no song.
    static func onAir(_ station: Station) -> String {
        guard station.kind == .radio else { return station.cardSubtitle }
        return [station.songTitle, station.songArtist]
            .filter { !$0.isEmpty }
            .joined(separator: " · ")
    }

    /// The line under the song: how many listen now, then the station's
    /// categories. "52 de ascultători acum · General · Muzica".
    static func details(listeners: Int?, categories: [String]) -> String {
        var parts: [String] = []
        if let listeners, listeners > 0 {
            let count = RomanianCount.phrase(
                listeners, one: "ascultător", many: "ascultători"
            )
            parts.append("\(count) acum")
        }
        return (parts + categories).joined(separator: " · ")
    }
}
