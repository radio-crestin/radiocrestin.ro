import SwiftUI

/// The song's lyrics over the whole player, as in Apple Music: the song on
/// the left, its words on the right in large lines.
///
/// Synced lyrics follow what the listener hears: the line being sung is
/// bright and stays a third of the way down, the others dimmed. A swipe
/// takes over and moves through the lines; a few seconds after the last
/// one, the lines follow the song again. Plain lyrics read verse by verse.
/// Back closes it (`NowPlayingView`).
struct LyricsView: View {
    let station: Station
    /// Where the listener is on the station's timeline (`AppState.heardClock`).
    let heardClock: HeardClock
    /// The heard song's lyrics; nil when it has none.
    let entry: SongLyricsStore.Entry?
    let onClose: () -> Void

    @Environment(\.displayScale) private var displayScale

    var body: some View {
        ZStack {
            backdrop
            HStack(alignment: .top, spacing: 96) {
                // "Gata" out of the song's column, which another song
                // replaces: the focus stays on it.
                VStack(alignment: .leading, spacing: Theme.Spacing.xl) {
                    songColumn
                    DoneButton(action: onClose)
                }
                content
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.leading, 120)
            .padding(.trailing, 80)
        }
    }

    // MARK: - Song

    private static let artworkSide: CGFloat = 360

    private var songColumn: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.md) {
            StationArtwork(
                station: station,
                cornerRadius: 24,
                targetSize: CGSize(width: Self.artworkSide, height: Self.artworkSide)
            )
            .shadow(color: .black.opacity(0.5), radius: 28, y: 10)
            .padding(.bottom, Theme.Spacing.md)
            Text(station.songTitle.isEmpty ? station.title : station.songTitle)
                .font(.system(size: 38, weight: .heavy))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(2)
            Text(station.songArtist.isEmpty ? " " : station.songArtist)
                .font(.system(size: 28))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
            Text(station.title.uppercased())
                .font(.system(size: 20, weight: .semibold))
                .tracking(1.2)
                .foregroundStyle(Theme.textTertiary)
                .lineLimit(1)
        }
        .frame(width: Self.artworkSide, alignment: .leading)
        .padding(.top, 180)
        // Another song fades in over the last, as on the player.
        .id(station.songTitle + station.songArtist)
        .transition(.opacity)
        .animation(.easeInOut(duration: 0.25), value: station.songTitle + station.songArtist)
    }

    /// The song's picture, blurred and dark behind the words.
    private var backdrop: some View {
        Theme.background
            .overlay {
                ArtworkImage(urls: StationArtwork.urls(
                    for: station, width: Self.artworkSide, scale: displayScale
                ))
            }
            .blur(radius: 80, opaque: true)
            .overlay(Color.black.opacity(0.72))
            .ignoresSafeArea()
            .accessibilityHidden(true)
    }

    // MARK: - Words

    @ViewBuilder
    private var content: some View {
        Group {
            switch entry {
            case .loaded(let lyrics) where !lyrics.isEmpty:
                if let lines = lyrics.synced, !lines.isEmpty,
                   let songStart = LyricsTiming.songStart(of: lyrics, on: station) {
                    SyncedLyricsList(lines: lines, songStart: songStart,
                                     rate: LyricsTiming.rate(of: lyrics, on: station), heardClock: heardClock)
                } else {
                    PlainLyricsList(verses: lyrics.verses.isEmpty
                        ? SongLyrics.verses(of: (lyrics.synced ?? []).map(\.text).joined(separator: "\n"))
                        : lyrics.verses)
                }
            case .loading:
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    // Holds the focus, so Back reaches the screen.
                    .focusable()
                    .focusEffectDisabled()
            case .failed:
                LyricsMessage(text: "Nu am putut încărca versurile. Încearcă din nou în câteva momente.")
            default:
                LyricsMessage(text: "Melodia aceasta nu are versuri.")
            }
        }
        // Another song's words, or the words after the spinner, fade in.
        .id(contentKey)
        .transition(.opacity)
        .animation(.easeInOut(duration: 0.25), value: contentKey)
    }

    private var contentKey: String {
        let state = switch entry {
        case .loaded: "loaded"
        case .loading: "loading"
        case .failed: "failed"
        case nil: "none"
        }
        return "\(station.songId)-\(state)"
    }
}

/// A message where the words would be: a focusable line, so the focus
/// stays on this screen.
private struct LyricsMessage: View {
    let text: String

    var body: some View {
        Text(text)
            .font(.system(size: 36, weight: .semibold))
            .foregroundStyle(Theme.textSecondary)
            .frame(maxWidth: 900, alignment: .leading)
            .padding(.top, 220)
            .focusable()
            .focusEffectDisabled()
    }
}

// MARK: - Synced

/// Lines lit as they are sung, kept in view as the song goes on.
private struct SyncedLyricsList: View {
    let lines: [LyricLine]
    let songStart: Date
    /// Seconds of the lines' timeline each second (`LyricsTiming.rate`).
    let rate: Double
    let heardClock: HeardClock

    /// The line being sung; nil in the introduction.
    @State private var current: Int?
    /// The listener moves through the lines; the song does not scroll them.
    @State private var isBrowsing = false
    @State private var resume: Task<Void, Never>?
    @FocusState private var focusedLine: Int?
    /// The line the screen put the focus on, to tell it from a swipe.
    @State private var placedFocus: Int?

    /// After the last swipe, the lines follow the song again.
    private static let browseTimeout: Duration = .seconds(4)
    /// Where the sung line stands: a third of the way down.
    private static let anchor = UnitPoint(x: 0, y: 0.32)

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView(.vertical, showsIndicators: false) {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(lines.indices, id: \.self) { index in
                        LyricLineRow(text: lines[index].text, emphasis: emphasis(of: index))
                            .id(index)
                            .focusable()
                            .focusEffectDisabled()
                            .focused($focusedLine, equals: index)
                    }
                }
                // The first line stands at the anchor before any scroll, and
                // the last one can reach it.
                .padding(.top, 330)
                .padding(.bottom, 620)
            }
            .mask(LyricsEdgeFade())
            .background { clock }
            .onChange(of: current) { _, _ in
                if !isBrowsing { follow(proxy, animated: true) }
            }
            .onChange(of: isBrowsing) { _, browsing in
                if !browsing { follow(proxy, animated: true) }
            }
            .onChange(of: focusedLine) { _, line in listenerMoved(to: line, proxy) }
            .task {
                // The focus engine registers the lines first.
                try? await Task.sleep(for: .milliseconds(60))
                follow(proxy, animated: false)
            }
            .onDisappear { resume?.cancel() }
        }
    }

    /// Reads which line is sung five times a second, from where the
    /// listener is in the song: the clock follows the buffer, pauses
    /// included, as the song shown does.
    private var clock: some View {
        TimelineView(.periodic(from: .now, by: 0.2)) { context in
            Color.clear.onChange(of: line(at: context.date), initial: true) { _, line in
                current = line
            }
        }
    }

    private func line(at date: Date) -> Int? {
        let elapsed = LyricsTiming.elapsed(songStart: songStart, heardClock: heardClock, at: date, rate: rate) ?? 0
        return LyricsTiming.currentLine(at: elapsed, in: lines)
    }

    private func emphasis(of index: Int) -> LyricLineRow.Emphasis {
        if isBrowsing {
            if index == focusedLine { return .lit }
            return index == current ? .sung : .dim
        }
        return index == (current ?? -1) ? .lit : .dim
    }

    /// Scrolls the sung line (the first one in the introduction) to the
    /// anchor and puts the focus on it, so a swipe starts from there.
    private func follow(_ proxy: ScrollViewProxy, animated: Bool) {
        let target = current ?? 0
        placedFocus = target
        focusedLine = target
        if animated {
            withAnimation(.spring(response: 0.55, dampingFraction: 0.9)) {
                proxy.scrollTo(target, anchor: Self.anchor)
            }
        } else {
            proxy.scrollTo(target, anchor: Self.anchor)
        }
    }

    /// A swipe moved the focus: the lines stop following the song, and the
    /// one swiped to takes the sung line's place on the screen.
    private func listenerMoved(to line: Int?, _ proxy: ScrollViewProxy) {
        guard let line, line != placedFocus else { return }
        placedFocus = nil
        isBrowsing = true
        withAnimation(.easeInOut(duration: 0.25)) {
            proxy.scrollTo(line, anchor: Self.anchor)
        }
        resume?.cancel()
        resume = Task {
            try? await Task.sleep(for: Self.browseTimeout)
            guard !Task.isCancelled else { return }
            isBrowsing = false
        }
    }

}

/// The words fade out at the top and the bottom of the screen.
private struct LyricsEdgeFade: View {
    var body: some View {
        LinearGradient(
            stops: [
                .init(color: .clear, location: 0),
                .init(color: .black, location: 0.12),
                .init(color: .black, location: 0.85),
                .init(color: .clear, location: 1),
            ],
            startPoint: .top,
            endPoint: .bottom
        )
    }
}

/// One synced line; a pause in the singing shows as a note.
private struct LyricLineRow: View {
    enum Emphasis {
        /// The line in focus: sung, or swiped to.
        case lit
        /// The line being sung while the listener looks at another.
        case sung
        case dim
    }

    let text: String
    let emphasis: Emphasis

    var body: some View {
        Text(text.isEmpty ? "♪" : text)
            .font(.system(size: 56, weight: .bold))
            .foregroundStyle(.white)
            .opacity(opacity)
            .scaleEffect(emphasis == .dim ? 0.96 : 1, anchor: .leading)
            .lineLimit(3)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.vertical, 16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .animation(.easeInOut(duration: 0.25), value: emphasis)
    }

    private var opacity: Double {
        switch emphasis {
        case .lit: 1
        case .sung: 0.7
        case .dim: 0.3
        }
    }
}

// MARK: - Plain

/// The words verse by verse; a swipe moves to the next verse and the page
/// follows the focus.
private struct PlainLyricsList: View {
    let verses: [String]

    @FocusState private var focusedVerse: Int?

    var body: some View {
        ScrollView(.vertical, showsIndicators: false) {
            VStack(alignment: .leading, spacing: 48) {
                ForEach(verses.indices, id: \.self) { index in
                    Text(verses[index])
                        .font(.system(size: 42, weight: .semibold))
                        .lineSpacing(14)
                        .foregroundStyle(.white)
                        .opacity(focusedVerse == index ? 1 : 0.45)
                        .animation(.easeInOut(duration: 0.25), value: focusedVerse)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .focusable()
                        .focusEffectDisabled()
                        .focused($focusedVerse, equals: index)
                }
            }
            .padding(.vertical, 180)
        }
        .mask(LyricsEdgeFade())
        .task {
            try? await Task.sleep(for: .milliseconds(60))
            focusedVerse = 0
        }
    }
}
