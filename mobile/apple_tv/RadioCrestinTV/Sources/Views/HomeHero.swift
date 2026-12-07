import SwiftUI

/// The top of the home screen's page: the station that plays (see
/// `HomeHeroStation`), shown large, with what its card has no room for
/// (the artist, the listeners, its categories) over a blur of its
/// picture. It scrolls away with the page.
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
    /// The categories the station is filed under, the first ones.
    let categories: [String]
    /// The playlist's item that plays, which the title names.
    var itemTitle: String? = nil
    /// A video plays behind the screen (`VideoBackdrop`): no blurred
    /// artwork over it.
    var showsVideo = false
    /// A playlist's item plays: its scrubber stands between the lines and
    /// the buttons (`HomeChrome`), the lines higher to make room.
    var hasScrubber = false
    /// The line under the title is a button over the hero (`HomeChrome`):
    /// a playlist's, which opens its items. Its room stays.
    var subtitleIsButton = false

    var body: some View {
        details
            .frame(maxWidth: .infinity, alignment: .topLeading)
            .frame(height: HomeLayout.heroHeight, alignment: .top)
            // Taller than the hero: it goes on under the first row, which
            // the page draws over it. It asks for the picture the
            // station's card shows, so it comes from memory.
            // One element: VoiceOver reads the station as a whole.
            .accessibilityElement(children: .combine)
    }

    // MARK: - Details

    /// The station's picture, then its lines.
    ///
    /// The picture is the same view from one station to the next, so
    /// the new station's fades in over the last one's (`ArtworkImage`).
    /// It was replaced with the lines at first, one view fading out as
    /// the other faded in: halfway both were half clear, the tile turned
    /// grey for a moment, and the placeholder's radio sign showed through
    /// the logo for as long as the fade.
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

            ZStack(alignment: .topLeading) {
                lines
                    // A new station's lines fade in as the last one's
                    // fade out, when the change is animated (see
                    // `PlayingStationHero`).
                    .id(station.id)
                    .transition(.opacity)
                    // A view on its way out of a `ZStack` goes to the
                    // back unless it has a z-index of its own.
                    .zIndex(1)
            }
            .padding(.top, HomeLayout.heroLinesInset(hasScrubber: hasScrubber))
            .animation(Self.songChange, value: hasScrubber)
            Spacer(minLength: 0)
        }
        .padding(.leading, HomeLayout.heroLeading)
        .padding(.top, HomeLayout.heroContentTop)
    }

    /// As on the player: the station's line (its name always, listeners,
    /// rating), the song in one line that slides when long, its artist.
    /// Without a song the title is the station's name, said twice.
    private var lines: some View {
        VStack(alignment: .leading, spacing: 0) {
            StationInfoLine(station: station)
                .frame(height: Self.statusHeight, alignment: .leading)
            MarqueeText(text: itemTitle ?? HomeHeroText.title(station),
                        font: .system(size: Self.titleSize, weight: .heavy))
                .foregroundStyle(Theme.textPrimary)
                .frame(height: Self.titleHeight, alignment: .leading)
                .padding(.top, Self.titleGap)
            Text(HomeHeroText.subtitle(station, categories: categories))
                .font(.system(size: Self.songSize))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
                .contentTransition(.opacity)
                .opacity(subtitleIsButton ? 0 : 1)
                .frame(height: Self.songHeight, alignment: .leading)
                .padding(.top, 6)
        }
        .frame(width: HomeLayout.heroLinesWidth, alignment: .leading)
        // Readable over a bright picture or video.
        .shadow(color: .black.opacity(0.6), radius: 10, y: 2)
        .animation(Self.songChange, value: itemTitle ?? HomeHeroText.title(station))
    }

    /// The app's content-change fade.
    private static let songChange: Animation = .easeInOut(duration: 0.25)

    static let titleGap: CGFloat = 8
    static let statusHeight = lineHeight(23, .bold) + 6

    private static let titleSize: CGFloat = 56

    // A line's height at its full size, kept when the line is empty or
    // its text is set smaller to fit.
    static let titleHeight = lineHeight(titleSize, .heavy)
    static let songHeight = lineHeight(songSize, .regular)
    static let songSize: CGFloat = 31

    /// The lines' height, from the station's line to the artist's:
    /// the buttons stand in the middle of the room under them.
    static let linesHeight = statusHeight + titleGap + titleHeight + 6 + songHeight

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

    /// The title line: the song on air, else the station's name.
    static func title(_ station: Station) -> String {
        station.kind == .radio && !station.songTitle.isEmpty ? station.songTitle : station.title
    }

    /// Under the title: the artist; without a song, what the station is
    /// (a playlist's items, or its categories).
    /// A playlist's item plays: it has a length to move through, on a
    /// scrubber between the hero's lines and its buttons.
    static func hasScrubber(_ station: Station, isCurrent: Bool, playsItem: Bool) -> Bool {
        station.kind == .playlist && isCurrent && playsItem
    }

    static func subtitle(_ station: Station, categories: [String]) -> String {
        if station.kind == .radio, !station.songTitle.isEmpty { return station.songArtist }
        if station.kind != .radio { return station.cardSubtitle }
        return categories.joined(separator: " · ")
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
