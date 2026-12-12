import SwiftUI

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
        case (.playing, _) where isConnecting: state = "Se conectează…"
        case (.playing, _): state = "Se redă acum"
        case (.paused, _): state = "În pauză"
        case (.notCurrent, .tv) where wasHeardLast:
            state = "Ultimul post urmărit"
        case (.notCurrent, .playlist) where wasHeardLast:
            state = "Ultimul playlist redat"
        case (.notCurrent, .radio) where wasHeardLast:
            state = "Ultimul post ascultat"
        case (.notCurrent, .radio): state = "În direct"
        case (.notCurrent, .tv): state = "TV în direct"
        case (.notCurrent, .playlist): state = "Playlist"
        }
        return isFavorite ? "\(state) · La favorite" : state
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
        case .notCurrent: kind == .radio ? "Pornește redarea postului" : "Pornește redarea"
        case .paused: "Reia redarea"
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
