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

    @Environment(\.displayScale) private var displayScale

    var body: some View {
        details
            .frame(maxWidth: .infinity, alignment: .topLeading)
            .frame(height: HomeLayout.heroHeight, alignment: .top)
            // Taller than the hero: it goes on under the first row, which
            // the page draws over it. It asks for the picture the
            // station's card shows, so it comes from memory.
            .background(alignment: .top) {
                HomeHeroBackdrop(urls: StationArtwork.urls(
                    for: station,
                    width: HomeLayout.tilePictureWidth,
                    scale: displayScale
                ))
            }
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
                cornerRadius: 22,
                targetSize: CGSize(
                    width: HomeLayout.heroArtworkSide,
                    height: HomeLayout.heroArtworkSide
                ),
                requestWidth: HomeLayout.tilePictureWidth
            )
            .shadow(color: .black.opacity(0.55), radius: 30, x: 0, y: 16)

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
            Spacer(minLength: 0)
        }
        .padding(.horizontal, HomeLayout.margin)
        .padding(.top, HomeLayout.heroContentTop)
    }

    private var lines: some View {
        let onAir = HomeHeroText.onAir(station)
        return VStack(alignment: .leading, spacing: 0) {
            Text(HomeHeroText.status(
                kind: station.kind,
                playback: playback,
                isConnecting: isConnecting,
                wasHeardLast: wasHeardLast,
                isFavorite: isFavorite
            ))
            .font(.system(size: 23, weight: .bold))
            .tracking(2.4)
            .foregroundStyle(Theme.primaryBright)
            .frame(height: Self.statusHeight, alignment: .leading)
            // "ÎN PAUZĂ" fades in over "SE AUDE ACUM", in place.
            .contentTransition(.opacity)
            .animation(Self.songChange, value: playback)
            .animation(Self.songChange, value: isConnecting)

            // Room after the name for the favorite, which `HomeChrome`
            // draws there (only it can take focus).
            HStack(spacing: Self.favoriteGap) {
                Self.title(station.title)
                Color.clear.frame(
                    width: HomeLayout.heroFavoriteSide, height: Self.titleHeight
                )
            }
            .padding(.top, Self.titleGap)

            Text(HomeHeroText.details(
                listeners: station.totalListeners,
                categories: categories
            ))
            .font(.system(size: Self.detailsSize))
            .foregroundStyle(Theme.textSecondary)
            .lineLimit(1)
            .frame(height: Self.detailsHeight, alignment: .leading)
            .padding(.top, 10)

            songLine(onAir)
                .padding(.top, 16)
        }
    }

    /// What is on air: the song and its artist, last, over the buttons.
    ///
    /// Every line has its place whether it has anything to show: a
    /// station's song is known a moment after it starts, and some report
    /// none. The song stood under the name, and the line of listeners
    /// under it jumped up and down as the song went and came. Last, an
    /// empty song line leaves room over the buttons and moves nothing.
    ///
    /// One sign for the line, playing or not: bars that move while the
    /// station plays and settle while it connects or is paused. A note
    /// that turned into a waveform changed twice in a second as a station
    /// started (connecting, then playing), which read as a flicker; the
    /// bars only change their pace.
    private func songLine(_ song: String) -> some View {
        HStack(spacing: 14) {
            PlayingBars(
                isPlaying: playback == .playing && !isConnecting,
                height: 26,
                color: Theme.primary
            )
            .frame(width: 34)
            Text(song)
                .font(.system(size: Self.songSize))
                .foregroundStyle(Theme.textPrimary.opacity(0.92))
                .lineLimit(1)
                // The next song fades in over the last, in place.
                .contentTransition(.opacity)
        }
        .opacity(song.isEmpty ? 0 : 1)
        .frame(height: Self.songHeight, alignment: .leading)
        .animation(Self.songChange, value: song)
        .accessibilityHidden(song.isEmpty)
    }

    /// The app's content-change fade.
    private static let songChange: Animation = .easeInOut(duration: 0.25)

    /// The station's name as the hero draws it, at its height; the chrome
    /// lays out the same text, hidden, to put the favorite after it.
    static func title(_ name: String) -> some View {
        Text(name)
            .font(.system(size: titleSize, weight: .heavy))
            .foregroundStyle(Theme.textPrimary)
            .lineLimit(1)
            .minimumScaleFactor(0.5)
            .frame(height: titleHeight, alignment: .leading)
    }

    static let favoriteGap: CGFloat = 20
    static let titleGap: CGFloat = 8
    /// From the hero's top to its name.
    static let titleTop: CGFloat = statusHeight + titleGap
    static let statusHeight = lineHeight(23, .bold)

    private static let titleSize: CGFloat = 76
    private static let detailsSize: CGFloat = 25
    private static let songSize: CGFloat = 31

    // A line's height at its full size, kept when the line is empty or
    // its text is set smaller to fit.
    static let titleHeight = lineHeight(titleSize, .heavy)
    private static let detailsHeight = lineHeight(detailsSize, .regular)
    private static let songHeight = lineHeight(songSize, .regular)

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
        switch (kind, playback) {
        case (.radio, .notCurrent): "Ascultă"
        case (.radio, .playing): "Pauză"
        case (.radio, .paused): "Reia"
        // Its picture and its controls are on Now Playing.
        case (.tv, _), (.playlist, _): "Deschide"
        }
    }

    /// Whether that button shows the pause sign: only for the radio
    /// that plays.
    static func playButtonPauses(
        kind: StationKind,
        playback: StationCard.Playback
    ) -> Bool {
        kind == .radio && playback == .playing
    }

    /// What a press on the station's card does, as `StationPress` has
    /// it: a radio plays where the listener is and opens Now Playing at
    /// the second press; a TV or playlist station opens it at once. The
    /// card's hint for VoiceOver. The hero said it too, in a line under
    /// the listeners, until it got buttons of its own (`HomeChrome`).
    static func press(
        kind: StationKind,
        playback: StationCard.Playback
    ) -> String {
        switch (kind, playback) {
        case (.radio, .notCurrent): "Apasă pentru a asculta"
        case (.radio, .paused): "Apasă pentru a relua"
        case (.radio, .playing): "Apasă pentru a deschide playerul"
        case (.tv, _), (.playlist, _): "Apasă pentru a deschide"
        }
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
