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
    /// words don't show: the lyrics button on the station's page shows them.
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
/// enough to read across the room.
///
/// Synced lyrics show the line being sung, large and bright, and the next
/// one faint under it (`LyricsWindow`); when its time comes, the sung line
/// glides up and fades while the next one rises into its place, growing
/// and brightening, in one slow ease (the user: "the animation to the
/// next verse must be much more ease"). Each line is laid out once, at a
/// size that keeps it on one line (`LyricLineFit`): being sung only
/// scales it, so it never wraps differently. Lyrics without times show a
/// line or two at a time, all as bright, turning every few seconds
/// (`PlainLyricsPages`): nothing pretends to follow the singing. They come
/// in once loaded, from the store the lyrics button shares (one fetch a
/// song), and fade out and in with the song.
struct AmbientLyrics: View {
    let station: Station
    let heardClock: HeardClock
    /// The song has lyrics and "Versuri pe ecranul de redare" is on.
    let isShown: Bool

    @ObservedObject private var store = SongLyricsStore.shared

    /// The sung line (on two lines at most) and the next one, faint.
    static let height: CGFloat = 260
    /// The lines' room: wide, clear of the right edge.
    static let width: CGFloat = 1600
    /// Above what plays.
    static let gap: CGFloat = 56
    /// From one line, or one page, to the next: slow and soft.
    static let move: Animation = .easeInOut(duration: 0.8)

    var body: some View {
        ZStack(alignment: .topLeading) {
            content
                .id(contentKey)
                .transition(.opacity)
        }
        // Its place is kept, empty, for a song without lyrics: it lies
        // where the screen shows nothing else, and a block that came and
        // went would leave words fading out of a place gone.
        .frame(maxWidth: Self.width, alignment: .topLeading)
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
        case .pages(let pages):
            AmbientLyricsPages(pages: pages, songStart: station.songStartDate,
                               heardClock: heardClock)
        case nil:
            EmptyView()
        }
    }

    private enum Words {
        case synced([LyricLine], songStart: Date)
        case pages([[String]])
    }

    /// What shows once the song's lyrics are loaded: its timed lines when
    /// the song's start is known, else its verses a page at a time.
    private var words: Words? {
        guard isShown, case .loaded(let lyrics)? = store.entries[station.songId] else { return nil }
        if let lines = lyrics.synced, !lines.isEmpty, let songStart = station.songStartDate {
            return .synced(lines, songStart: songStart)
        }
        let verses = lyrics.verses.isEmpty
            ? SongLyrics.verses(of: (lyrics.synced ?? []).map(\.text).joined(separator: "\n"))
            : lyrics.verses
        let pages = PlainLyricsPages.pages(of: verses)
        return pages.isEmpty ? nil : .pages(pages)
    }

    private var contentKey: String {
        let shown = switch words {
        case .synced: "synced"
        case .pages: "pages"
        case nil: "none"
        }
        return "\(station.songId)-\(shown)"
    }
}

// MARK: - Synced

/// The sung line and the next one, moving on as the song is heard.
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
        VStack(alignment: .leading, spacing: 18) {
            ForEach(Array(LyricsWindow.lines(around: current, count: lines.count)), id: \.self) { index in
                AmbientLyricLine(
                    text: lines[index].text,
                    isSung: LyricsWindow.distance(of: index, from: current) == 0
                )
                .transition(.asymmetric(
                    insertion: .opacity.combined(with: .offset(y: 36)),
                    removal: .opacity.combined(with: .offset(y: -56))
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
                withAnimation(AmbientLyrics.move) { current = line }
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

/// One line, laid out at its fitted size whether sung or not; the next
/// line is the same layout scaled down and faint, so it grows into the
/// sung one without wrapping anew. A pause in the singing shows as a note.
private struct AmbientLyricLine: View {
    let text: String
    let isSung: Bool

    var body: some View {
        let shown = text.isEmpty ? "♪" : text
        Text(shown)
            .font(Font(LyricLineFit.font(ofSize: LyricLineFit.fontSize(for: shown, room: AmbientLyrics.width))))
            .foregroundStyle(.white)
            .lineLimit(2)
            .fixedSize(horizontal: false, vertical: true)
            .frame(width: AmbientLyrics.width, alignment: .leading)
            .shadow(color: .black.opacity(0.55), radius: 14)
            .scaleEffect(LyricLineFit.scale(isSung: isSung), anchor: .topLeading)
            .opacity(LyricsWindow.opacity(atDistance: isSung ? 0 : 1))
    }
}

// MARK: - Plain

/// Lyrics without times: a page of a line or two, all as bright, the next
/// page rising in as this one glides up every few seconds.
private struct AmbientLyricsPages: View {
    let pages: [[String]]
    /// The pages follow the song's time when it is known.
    let songStart: Date?
    let heardClock: HeardClock

    @State private var shownSince = Date()

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            let index = PlainLyricsPages.page(at: elapsed(at: context.date), count: pages.count)
            ZStack(alignment: .topLeading) {
                VStack(alignment: .leading, spacing: 18) {
                    ForEach(Array(pages[index].enumerated()), id: \.offset) { _, line in
                        AmbientLyricLine(text: line, isSung: true)
                    }
                }
                .id(index)
                .transition(.asymmetric(
                    insertion: .opacity.combined(with: .offset(y: 36)),
                    removal: .opacity.combined(with: .offset(y: -56))
                ))
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .animation(AmbientLyrics.move, value: index)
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
            colors: [.black.opacity(0.55), .black.opacity(0.3), .clear],
            center: .center
        )
        .frame(width: 1800, height: 900)
        .offset(x: -380)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// "Melodia are versuri", beside the song on the resting screen while
/// "Versuri pe ecranul de redare" is off: the lyrics button on the
/// station's page, or Settings, shows the words.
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
