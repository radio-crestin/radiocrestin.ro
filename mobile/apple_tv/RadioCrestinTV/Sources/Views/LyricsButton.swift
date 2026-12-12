import SwiftUI

/// The player's lyrics button: a toggle for the heard song's words on the
/// playing screen, the same value as Settings' "Versuri pe ecranul de
/// redare" (`AmbientSettings.showsRestingLyrics`); the user: "the verses
/// button should have two states, so that it can be enabled or disabled".
/// On, its bubble is filled pink and its name says it hides them; off, an
/// outline that shows them.
///
/// It keeps its place when the song has none, empty and out of the focus's
/// reach, so nothing beside it moves from song to song. It fetches the
/// song's lyrics as soon as it shows, so the playing screen has them at
/// once.
struct LyricsButton: View {
    let station: Station
    @ObservedObject var settings: AmbientSettings
    var size: CGFloat = CircleControl.side
    var onFocusChange: ((String, Bool) -> Void)? = nil

    @ObservedObject private var store = SongLyricsStore.shared

    var body: some View {
        let isOn = settings.showsRestingLyrics
        CircleControl(
            icon: Self.icon(isOn: isOn),
            tint: isOn ? Theme.primary : Theme.textPrimary,
            isSelected: isOn,
            label: Self.name(isOn: isOn),
            isFocusable: hasLyrics,
            size: size,
            onFocusChange: onFocusChange
        ) {
            Self.press(settings)
        }
        .opacity(hasLyrics ? 1 : 0)
        .animation(.easeInOut(duration: 0.25), value: hasLyrics)
        .accessibilityHidden(!hasLyrics)
        .task(id: hasLyrics ? station.songId : 0) {
            guard hasLyrics else { return }
            await store.load(songId: station.songId)
        }
    }

    /// A press: the words on the playing screen, on or off, as Settings'
    /// row (the same value).
    static func press(_ settings: AmbientSettings) {
        settings.showsRestingLyrics.toggle()
    }

    /// The name under it in focus: what a press does.
    static func name(isOn: Bool) -> String {
        isOn ? "Ascunde versurile" : "Arată versurile"
    }

    /// A filled bubble while the words show, an outline while they don't.
    static func icon(isOn: Bool) -> String {
        isOn ? "quote.bubble.fill" : "quote.bubble"
    }

    /// Whether the button shows: the heard song has lyrics. The player's
    /// buttons ask it too, to know whether it stands after them.
    static func shows(for station: Station) -> Bool {
        #if DEBUG
        if LyricsFixture.isOn { return station.songId > 0 }
        #endif
        return station.songHasLyrics
    }

    private var hasLyrics: Bool { Self.shows(for: station) }
}
