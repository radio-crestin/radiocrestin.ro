import SwiftUI

/// What the resting screen needs for the heard song's lyrics.
struct AmbientLyricsSource: Equatable {
    /// Where the listener is on the station's timeline (`AppState.heardClock`).
    let heardClock: HeardClock
    /// "Versuri pe ecranul de redare" (`AmbientSettings.showsRestingLyrics`):
    /// the words; off, a notice that the song has some.
    let showsWords: Bool
}

/// The heard song's lyrics over the band, or the notice that it has some.
struct BandLyrics {
    let station: Station?
    let player: AudioPlayer
    let source: AmbientLyricsSource?

    /// The heard song's lyrics above what plays, when it has some and the
    /// words show; nothing otherwise.
    @MainActor @ViewBuilder
    var block: some View {
        if let station, let source {
            AmbientLyrics(
                station: station,
                heardClock: source.heardClock,
                isShown: source.showsWords && songHasLyrics
            )
        }
    }

    /// "Melodia are versuri" beside the song, when it has lyrics and the
    /// words don't show: the lyrics button on the station's page shows them.
    @MainActor
    var showsNotice: Bool {
        source?.showsWords == false && songHasLyrics
    }

    /// A radio's song with lyrics; a video rests alone.
    @MainActor
    private var songHasLyrics: Bool {
        guard let station, station.kind == .radio, !player.isVideoContent else { return false }
        return LyricsToggle.shows(for: station)
    }
}

/// The heard song's lyrics on the resting screen, above what plays, large
/// enough to read across the room.
///
/// Synced lyrics show three lines of one column, all at one size: the one
/// sung, white, between the one before it and the one after it, dimmed
/// (`LyricsWindow`). A line comes a little before it is sung, to be read
/// first (`LyricsLead`); the column then scrolls up by that line's height
/// in one soft ease while the new line brightens and the old one dims, and
/// lines come and go through the window's faded edges (the user: "like a
/// scrolling, not a scalling thing"). The size is the one at which all
/// the song's lines stay on one line (`LyricsColumn`). Lyrics without times
/// show two lines at a time, all as bright, between the line before and
/// the one after, dimmed, scrolling up by a page every few seconds
/// (`PlainLyricsPages`): nothing pretends to follow the singing. They come in once loaded, from the store the lyrics button
/// shares (one fetch a song), and fade out and in with the song.
struct AmbientLyrics: View {
    let station: Station
    let heardClock: HeardClock
    /// The song has lyrics and "Versuri pe ecranul de redare" is on.
    let isShown: Bool

    @ObservedObject private var store = SongLyricsStore.shared

    /// The taller window, a page's, at the largest size, and its faded
    /// edges: the timed lines' stands at its bottom.
    static let height: CGFloat = LyricsColumn.height(
        for: LyricLineFit.size, rows: PlainLyricsPages.windowRows
    )
    /// The lines' room: wide, from the screen's left edge with the picture
    /// under it (the user: "the song lyrics should be displayed aligned to
    /// left"; from the song's name before), clear of the right edge.
    static let width: CGFloat = 1600
    /// Above what plays, the middle line about the screen's middle.
    static let gap: CGFloat = 72
    /// From one line, or one page, to the next: a slow, soft scroll.
    static let move: Animation = .easeInOut(duration: 0.75)

    var body: some View {
        ZStack(alignment: .bottomLeading) {
            content
                .id(contentKey)
                .transition(.opacity)
        }
        // Its place is kept, empty, for a song without lyrics: it lies
        // where the screen shows nothing else, and a block that came and
        // went would leave words fading out of a place gone. A smaller
        // song's window stands at its bottom, by the song.
        .frame(maxWidth: Self.width, alignment: .bottomLeading)
        .frame(height: Self.height, alignment: .bottomLeading)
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

    /// What shows once the song's lyrics are loaded: its timed lines when
    /// the song's start is known, else its verses a page at a time.
    private var words: RestingWords? {
        guard isShown, case .loaded(let lyrics)? = store.entries[station.songId] else { return nil }
        return RestingWords.of(lyrics, songStart: station.songStartDate)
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

/// The sung line between the one before and the one after, scrolling on
/// as the song is heard.
private struct AmbientSyncedLyrics: View {
    let lines: [LyricLine]
    let songStart: Date
    let heardClock: HeardClock
    private let texts: [String]
    private let column: LyricsColumn

    /// The line shown as sung; nil before the first one comes.
    @State private var current: Int?

    init(lines: [LyricLine], songStart: Date, heardClock: HeardClock) {
        self.lines = lines
        self.songStart = songStart
        self.heardClock = heardClock
        texts = lines.map { $0.text.isEmpty ? "♪" : $0.text }
        column = LyricsColumn(texts: texts, room: AmbientLyrics.width)
        // Placed at once where the song is, not scrolled there.
        _current = State(initialValue: Self.line(at: .now, in: lines, songStart: songStart,
                                                 heardClock: heardClock))
    }

    var body: some View {
        let middle = LyricsWindow.middle(current, count: lines.count)
        LyricsColumnView(
            texts: texts,
            column: column,
            rows: max(0, middle - 2)..<min(lines.count, middle + 3),
            offset: column.offset(showing: middle, at: column.middleSlot)
        ) { index in
            LyricsWindow.opacity(of: index, current: current, count: lines.count)
        }
        .background { clock }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(texts[middle])
    }

    /// Reads which line is shown five times a second, from where the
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
        return LyricsLead.shownLine(at: elapsed, in: lines)
    }
}

// MARK: - Plain

/// Lyrics without times: a page of a line or two, all as bright, between
/// the line before and the one after, dimmed; the column scrolling up by a
/// page every few seconds. After the last page the first fades back in.
private struct AmbientLyricsPages: View {
    let pages: [[String]]
    /// The pages follow the song's time when it is known.
    let songStart: Date?
    let heardClock: HeardClock
    private let texts: [String]
    private let firstLines: [Int]
    private let column: LyricsColumn

    @State private var shownSince = Date()

    init(pages: [[String]], songStart: Date?, heardClock: HeardClock) {
        self.pages = pages
        self.songStart = songStart
        self.heardClock = heardClock
        texts = pages.flatMap { $0 }
        firstLines = PlainLyricsPages.firstLines(of: pages)
        column = LyricsColumn(texts: texts, room: AmbientLyrics.width,
                              rows: PlainLyricsPages.windowRows)
    }

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            let elapsed = elapsed(at: context.date)
            let page = PlainLyricsPages.page(at: elapsed, count: pages.count)
            let round = PlainLyricsPages.round(at: elapsed, count: pages.count)
            let first = firstLines[page]
            let shown = first..<(first + pages[page].count)
            LyricsColumnView(
                texts: texts,
                column: column,
                rows: max(0, first - 2)..<min(texts.count, shown.upperBound + 2),
                offset: column.offset(showing: first, at: column.middleSlot)
            ) { index in
                PlainLyricsPages.opacity(of: index, page: shown)
            }
            .id(round)
            .transition(.opacity)
            .animation(AmbientLyrics.move, value: page)
            .animation(.easeInOut(duration: 0.9), value: round)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(pages[page].joined(separator: " "))
        }
    }

    private func elapsed(at date: Date) -> TimeInterval {
        if let elapsed = LyricsTiming.elapsed(songStart: songStart, heardClock: heardClock, at: date) {
            return elapsed
        }
        return date.timeIntervalSince(shownSince)
    }
}

// MARK: - Column

/// A window on a column of lyrics lines, all at the column's size, its
/// top and bottom faded. Only the lines near the window are drawn; each
/// stands at its place in the column, moved by `offset`, so a change of
/// `offset` scrolls them all together, and a change of their brightness
/// in the same animation brightens and dims them as they move.
private struct LyricsColumnView: View {
    let texts: [String]
    let column: LyricsColumn
    /// The lines drawn: the ones in sight and the ones about to come or
    /// just gone, out of sight.
    let rows: Range<Int>
    let offset: CGFloat
    let brightness: (Int) -> Double

    var body: some View {
        let font = Font(LyricLineFit.font(ofSize: column.size))
        ZStack(alignment: .topLeading) {
            ForEach(Array(rows), id: \.self) { index in
                Text(texts[index])
                    .font(font)
                    .foregroundStyle(.white)
                    .lineLimit(2)
                    .frame(width: AmbientLyrics.width, height: column.rowHeights[index],
                           alignment: .topLeading)
                    .shadow(color: .black.opacity(0.55), radius: 14)
                    .opacity(brightness(index))
                    .offset(y: column.top(of: index) + offset)
                    .transition(.opacity)
            }
        }
        .frame(width: AmbientLyrics.width, height: column.height, alignment: .topLeading)
        .mask { edgeFade }
        .background(alignment: .leading) { LyricsShade() }
    }

    /// Clear at the top and the bottom, where lines come and go.
    private var edgeFade: some View {
        let edge = column.edge / column.height
        return LinearGradient(
            stops: [
                .init(color: .clear, location: 0),
                .init(color: .black, location: edge),
                .init(color: .black, location: 1 - edge),
                .init(color: .clear, location: 1),
            ],
            startPoint: .top, endPoint: .bottom
        )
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
