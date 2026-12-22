import SwiftUI

/// The switch for the heard song's words on the playing screen, a row of
/// the Settings menu on the station page (the user: "move verse display in
/// the settings menu, and by default it should be enabled"; it was a
/// button after dislike). The same value as Settings' "Versuri pe ecranul
/// de redare" (`AmbientSettings.showsRestingLyrics`).
enum LyricsToggle {
    /// A press: the words on the playing screen, on or off.
    @MainActor
    static func press(_ settings: AmbientSettings) {
        settings.showsRestingLyrics.toggle()
    }

    /// The row's name: what a press does.
    static func name(isOn: Bool) -> String {
        isOn ? "Ascunde versurile" : "Arată versurile"
    }

    /// A filled bubble while the words show, an outline while they don't.
    static func icon(isOn: Bool) -> String {
        isOn ? "quote.bubble.fill" : "quote.bubble"
    }

    /// Whether the heard song has lyrics to show.
    static func shows(for station: Station) -> Bool {
        #if DEBUG
        if LyricsFixture.isOn { return station.songId > 0 }
        #endif
        return station.songHasLyrics
    }

    /// Fetches the heard song's lyrics while its page shows, so the playing
    /// screen has them at once.
    static func preload(for station: Station) async {
        guard shows(for: station) else { return }
        await SongLyricsStore.shared.load(songId: station.songId)
    }
}

/// "Arată versurile" / "Ascunde versurile", in the Settings menu: pink
/// while the words show, as the fireplace's row while the fire burns.
struct LyricsMenuRow: View {
    @ObservedObject var settings: AmbientSettings

    var body: some View {
        let isOn = settings.showsRestingLyrics
        CornerMenuRow(
            icon: LyricsToggle.icon(isOn: isOn),
            title: LyricsToggle.name(isOn: isOn),
            isOn: isOn
        ) {
            LyricsToggle.press(settings)
        }
    }
}
