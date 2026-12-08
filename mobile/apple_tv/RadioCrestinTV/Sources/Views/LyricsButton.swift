import SwiftUI

/// The player's lyrics button: a round button that opens the heard song's
/// lyrics full screen (`LyricsView`).
///
/// It keeps its place when the song has none, empty and out of the focus's
/// reach, so nothing beside it moves from song to song. It follows the song
/// shown, which on the audio's clock is the one heard, and fetches its
/// lyrics as soon as it shows, so they open at once.
struct LyricsButton: View {
    let station: Station
    /// Where the listener is on the station's timeline (`AppState.heardClock`).
    let heardClock: HeardClock
    /// Whether the lyrics show; the player keeps its idle screen away
    /// meanwhile.
    @Binding var isPresented: Bool
    var size: CGFloat = CircleControl.side
    var onFocusChange: ((String, Bool) -> Void)? = nil

    @ObservedObject private var store = SongLyricsStore.shared

    var body: some View {
        CircleControl(
            icon: "quote.bubble",
            label: "Versuri",
            isFocusable: hasLyrics,
            size: size,
            onFocusChange: onFocusChange
        ) {
            isPresented = true
        }
        .opacity(hasLyrics ? 1 : 0)
        .animation(.easeInOut(duration: 0.25), value: hasLyrics)
        .accessibilityHidden(!hasLyrics)
        .task(id: hasLyrics ? station.songId : 0) {
            guard hasLyrics else { return }
            await store.load(songId: station.songId)
        }
        // The remote's presses over the lyrics happen in their own window,
        // out of the idle timer's sight: closing them counts as using the
        // remote, or the player's idle screen would show at once.
        .fullScreenCover(
            isPresented: $isPresented,
            onDismiss: { ActivityMonitor.shared.noteActivity() }
        ) {
            LyricsView(station: station, heardClock: heardClock, entry: entry,
                       onClose: { isPresented = false })
                .onExitCommand { isPresented = false }
                // Tried again here when the fetch failed before.
                .task(id: station.songId) { await store.load(songId: station.songId) }
        }
        // Another station has another song: its lyrics are not these.
        .onChange(of: station.id) { _, _ in isPresented = false }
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

    /// What the lyrics screen shows: nil when the song has none, loading
    /// until the fetch answers.
    private var entry: SongLyricsStore.Entry? {
        guard hasLyrics else { return nil }
        return store.entries[station.songId] ?? .loading
    }
}
