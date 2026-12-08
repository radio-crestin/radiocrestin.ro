import SwiftUI

/// What the resting screen needs for the heard song's lyrics.
struct AmbientLyricsSource: Equatable {
    /// Where the listener is on the station's timeline (`AppState.heardClock`).
    let heardClock: HeardClock
    /// "Versuri pe ecranul de redare" (`AmbientSettings.showsRestingLyrics`):
    /// the words; off, a notice that the song has some.
    let showsWords: Bool
}

extension AmbientView {
    /// The heard song's lyrics above what plays, when it has some and the
    /// words show; nothing otherwise.
    @ViewBuilder
    var lyricsBlock: some View {
        if let station, let lyrics {
            AmbientLyrics(
                station: station,
                heardClock: lyrics.heardClock,
                isShown: lyrics.showsWords && songHasLyrics
            )
        }
    }

    /// "Melodia are versuri" beside the song, when it has lyrics and the
    /// words don't show: they open from the station's page.
    var showsLyricsNotice: Bool {
        lyrics?.showsWords == false && songHasLyrics
    }

    /// A radio's song with lyrics; a video rests alone.
    private var songHasLyrics: Bool {
        guard let station, station.kind == .radio, !player.isVideoContent else { return false }
        return LyricsButton.shows(for: station)
    }
}

/// The heard song's lyrics on the resting screen, above what plays, large
/// enough to read from the sofa.
///
/// Synced lyrics show as a window of five lines that moves down the song
/// as the listener hears it (`LyricsWindow`): the line sung large and
/// bright, the next ones fading, the one just sung dim. Lyrics without
/// times show a verse at a time (`VersePaging`). They come in once loaded,
/// from the store the lyrics button shares (one fetch a song), and fade
/// out and in with the song.
struct AmbientLyrics: View {
    let station: Station
    let heardClock: HeardClock
    /// The song has lyrics and "Versuri pe ecranul de redare" is on.
    let isShown: Bool

    @ObservedObject private var store = SongLyricsStore.shared

    /// Five lines, the sung one on two.
    static let height: CGFloat = 400
    /// Clear of the clock's column.
    static let maxWidth: CGFloat = 1250
    /// Above what plays.
    static let gap: CGFloat = 56

    var body: some View {
        ZStack(alignment: .topLeading) {
            content
                .id(contentKey)
                .transition(.opacity)
        }
        // Its place is kept, empty, for a song without lyrics: it lies
        // where the screen shows nothing else, and a block that came and
        // went would leave words fading out of a place gone.
        .frame(maxWidth: Self.maxWidth, alignment: .topLeading)
        .frame(height: Self.height, alignment: .topLeading)
        .padding(.bottom, Self.gap)
        .animation(.easeInOut(duration: 0.9), value: contentKey)
        .task(id: isShown ? station.songId : 0) {
            guard isShown else { return }
            await store.load(songId: station.songId)
        }
    }

    @ViewBuilder
    private var content: some View {
        switch words {
        case .synced(let lines, let songStart):
            AmbientSyncedLyrics(lines: lines, songStart: songStart, heardClock: heardClock)
        case .verses(let verses):
            AmbientVerses(verses: verses, songStart: station.songStartDate, heardClock: heardClock)
        case nil:
            EmptyView()
        }
    }

    private enum Words {
        case synced([LyricLine], songStart: Date)
        case verses([String])
    }

    /// What shows once the song's lyrics are loaded: its timed lines when
    /// the song's start is known, else its verses.
    private var words: Words? {
        guard isShown, case .loaded(let lyrics)? = store.entries[station.songId] else { return nil }
        if let lines = lyrics.synced, !lines.isEmpty, let songStart = station.songStartDate {
            return .synced(lines, songStart: songStart)
        }
        let verses = lyrics.verses.isEmpty
            ? SongLyrics.verses(of: (lyrics.synced ?? []).map(\.text).joined(separator: "\n"))
            : lyrics.verses
        return verses.isEmpty ? nil : .verses(verses)
    }

    private var contentKey: String {
        let shown = switch words {
        case .synced: "synced"
        case .verses: "verses"
        case nil: "none"
        }
        return "\(station.songId)-\(shown)"
    }
}

// MARK: - Synced

/// The window of lines around the one sung, moving a line at a time.
private struct AmbientSyncedLyrics: View {
    let lines: [LyricLine]
    let songStart: Date
    let heardClock: HeardClock

    /// The line being sung; nil in the introduction.
    @State private var current: Int?

    init(lines: [LyricLine], songStart: Date, heardClock: HeardClock) {
        self.lines = lines
        self.songStart = songStart
        self.heardClock = heardClock
        // Placed at once where the song is, not moved there.
        _current = State(initialValue: Self.line(at: .now, in: lines, songStart: songStart,
                                                 heardClock: heardClock))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            ForEach(Array(LyricsWindow.lines(around: current, count: lines.count)), id: \.self) { index in
                AmbientLyricLine(
                    text: lines[index].text,
                    distance: LyricsWindow.distance(of: index, from: current)
                )
                .transition(.asymmetric(
                    insertion: .opacity.combined(with: .offset(y: 40)),
                    removal: .opacity.combined(with: .offset(y: -40))
                ))
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(alignment: .leading) { LyricsShade() }
        .background { clock }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(current.map { lines[$0].text } ?? "")
    }

    /// Reads which line is sung five times a second, from where the
    /// listener is in the song: paused, the lines stay.
    private var clock: some View {
        TimelineView(.periodic(from: .now, by: 0.2)) { context in
            Color.clear.onChange(of: line(at: context.date)) { _, line in
                withAnimation(.spring(response: 0.7, dampingFraction: 0.9)) {
                    current = line
                }
            }
        }
    }

    private func line(at date: Date) -> Int? {
        Self.line(at: date, in: lines, songStart: songStart, heardClock: heardClock)
    }

    private static func line(
        at date: Date, in lines: [LyricLine], songStart: Date, heardClock: HeardClock
    ) -> Int? {
        let elapsed = LyricsTiming.elapsed(songStart: songStart, heardClock: heardClock, at: date) ?? 0
        return LyricsTiming.currentLine(at: elapsed, in: lines)
    }
}

/// One line of the window: the sung one grows as it comes, the others
/// shrink and dim with their distance from it. A pause shows as a note.
private struct AmbientLyricLine: View {
    let text: String
    let distance: Int

    var body: some View {
        Text(text.isEmpty ? "♪" : text)
            .modifier(AnimatableFontSize(size: distance == 0 ? 58 : 38))
            .foregroundStyle(.white)
            .lineLimit(2)
            .fixedSize(horizontal: false, vertical: true)
            .shadow(color: .black.opacity(0.55), radius: 14)
            .opacity(LyricsWindow.opacity(atDistance: distance))
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A font size that moves from one size to the next, so the sung line
/// grows rather than jumps.
private struct AnimatableFontSize: ViewModifier, Animatable {
    var size: CGFloat

    var animatableData: CGFloat {
        get { size }
        set { size = newValue }
    }

    func body(content: Content) -> some View {
        content.font(.system(size: size, weight: .bold))
    }
}

// MARK: - Plain

/// Lyrics without times: a verse at a time, the next one fading in every
/// few seconds.
private struct AmbientVerses: View {
    let verses: [String]
    /// The verses follow the song's time when it is known.
    let songStart: Date?
    let heardClock: HeardClock

    @State private var shownSince = Date()

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            let index = VersePaging.verse(at: elapsed(at: context.date), count: verses.count)
            ZStack(alignment: .leading) {
                Text(verses[index])
                    .font(.system(size: 42, weight: .bold))
                    .lineSpacing(12)
                    .foregroundStyle(.white)
                    .minimumScaleFactor(0.6)
                    .shadow(color: .black.opacity(0.55), radius: 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                    .id(index)
                    .transition(.opacity)
            }
            .animation(.easeInOut(duration: 1.2), value: index)
        }
        .background(alignment: .leading) { LyricsShade() }
    }

    private func elapsed(at date: Date) -> TimeInterval {
        if let elapsed = LyricsTiming.elapsed(songStart: songStart, heardClock: heardClock, at: date) {
            return elapsed
        }
        return date.timeIntervalSince(shownSince)
    }
}

// MARK: - Shade and notice

/// A soft dark glow behind the words, so they read on a bright picture.
private struct LyricsShade: View {
    var body: some View {
        EllipticalGradient(
            colors: [.black.opacity(0.45), .black.opacity(0.2), .clear],
            center: .center
        )
        .frame(width: 1700, height: 860)
        .offset(x: -420)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// "Melodia are versuri", beside the song on the resting screen while
/// "Versuri pe ecranul de redare" is off: the lyrics open from the
/// station's page.
struct AmbientLyricsNotice: View {
    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "quote.bubble")
                .font(.system(size: 20, weight: .semibold))
            Text("Melodia are versuri")
                .font(.system(size: 21, weight: .semibold))
        }
        .foregroundStyle(.white.opacity(0.92))
        .padding(.horizontal, 18)
        .padding(.vertical, 8)
        .background(.black.opacity(0.32), in: Capsule())
        .overlay(Capsule().strokeBorder(.white.opacity(0.28), lineWidth: 1.5))
    }
}
