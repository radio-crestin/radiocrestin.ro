import SwiftUI

/// "Melodii recente": the station's last songs, one per row. Up and down
/// move among them; a press
/// on one opens a code that finds it on YouTube from the phone. With
/// `onNearEnd`, older songs come in under the last ones as the focus
/// nears them.
struct RecentSongsList: View {
    let entries: [SongEntry]
    /// The broadcast moment the listener hears; the times count back from
    /// it (see `HeardClock`).
    let heardNow: (Date) -> Date
    let onOpen: (SongEntry) -> Void

    /// Rows shown at once; a half row peeks under the last one, so the
    /// list shows it goes on.
    var visibleRows: CGFloat = 3.5
    /// Older songs are on their way: a spinner closes the list.
    var isLoadingMore = false
    /// Asks for older songs, when the focus reaches one of the last
    /// `nearEndRows` rows, or when rows come in while it is there.
    var onNearEnd: (() -> Void)?

    static let nearEndRows = 3
    static let rowHeight: CGFloat = 76
    private static let rowSpacing: CGFloat = 8
    /// Room around the rows for the focused one's lift.
    private static let focusRoom: CGFloat = 18
    /// How often the times are worked out again.
    private static let ageRefresh: TimeInterval = 10

    /// The sheet opens on the newest song, not on its way back.
    @FocusState private var focusedEntry: SongEntry.ID?

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
            Text("Melodii recente")
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(Theme.textSecondary)
                .accessibilityAddTraits(.isHeader)
            TimelineView(.periodic(from: .now, by: Self.ageRefresh)) { context in
                let now = heardNow(context.date)
                ScrollView(.vertical, showsIndicators: false) {
                    LazyVStack(spacing: Self.rowSpacing) {
                        ForEach(entries) { entry in
                            Button { onOpen(entry) } label: {
                                RecentSongRow(entry: entry, heardNow: now)
                            }
                            .buttonStyle(QuietRowStyle())
                            .focused($focusedEntry, equals: entry.id)
                            .accessibilityHint(entry.hasYouTubeVideo
                                ? "Arată opțiunile pentru a vedea clipul pe televizor sau pe telefon"
                                : "Arată codul QR pentru căutarea melodiei pe YouTube")
                        }
                        if isLoadingMore {
                            LoadingMoreRow()
                        }
                    }
                    .padding(Self.focusRoom)
                }
                .frame(height: listHeight)
            }
            .focusSection()
            .defaultFocus($focusedEntry, entries.first?.id, priority: .userInitiated)
            .onChange(of: focusedEntry) { askIfNearEnd() }
            .onChange(of: entries.count) { askIfNearEnd() }
            // The rows line up with the column; their room hangs outside.
            .padding(.horizontal, -Self.focusRoom)
        }
    }

    private var listHeight: CGFloat {
        let rowCount = entries.count + (isLoadingMore ? 1 : 0)
        let rows = min(CGFloat(rowCount), visibleRows)
        return rows * (Self.rowHeight + Self.rowSpacing)
            - Self.rowSpacing + 2 * Self.focusRoom
    }

    private func askIfNearEnd() {
        guard let onNearEnd, let focusedEntry,
              entries.suffix(Self.nearEndRows).contains(where: { $0.id == focusedEntry })
        else { return }
        onNearEnd()
    }
}

/// The end of the list while older songs load: a spinner where the next
/// row comes, not focusable.
private struct LoadingMoreRow: View {
    var body: some View {
        ProgressView()
            .frame(maxWidth: .infinity)
            .frame(height: RecentSongsList.rowHeight)
            .accessibilityLabel("Se încarcă melodii mai vechi")
    }
}

/// A row that keeps out of the way until it has the focus: no plate and
/// softer text at rest; in focus, a light plate, lifted, as tvOS's own.
private struct QuietRowStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        QuietRow(configuration: configuration)
    }

    private struct QuietRow: View {
        let configuration: ButtonStyleConfiguration
        @Environment(\.isFocused) private var isFocused

        var body: some View {
            configuration.label
                .padding(.horizontal, 16)
                .frame(height: RecentSongsList.rowHeight)
                .foregroundStyle(isFocused ? Color.black : Color.white)
                .opacity(isFocused ? 1 : 0.6)
                .background(
                    RoundedRectangle(cornerRadius: 14)
                        .fill(Color.white.opacity(isFocused ? 0.95 : 0))
                )
                .scaleEffect(isFocused ? 1.03 : 1)
                .shadow(color: .black.opacity(isFocused ? 0.35 : 0), radius: 14, y: 8)
                .animation(.easeOut(duration: 0.18), value: isFocused)
        }
    }
}

/// One song: its picture, title and artist, how long ago it aired, and a
/// sign that a press finds it on YouTube.
private struct RecentSongRow: View {
    let entry: SongEntry
    let heardNow: Date

    @Environment(\.displayScale) private var displayScale
    @Environment(\.isFocused) private var isFocused

    private static let thumbnailSide: CGFloat = 56

    var body: some View {
        HStack(spacing: Theme.Spacing.md) {
            thumbnail
            VStack(alignment: .leading, spacing: 2) {
                Text(entry.title)
                    .font(.system(size: 24, weight: .semibold))
                    .lineLimit(1)
                Text(entry.artist.isEmpty ? " " : entry.artist)
                    .font(.system(size: 20))
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            Spacer(minLength: Theme.Spacing.md)
            Text(SongAge.phrase(startedAt: entry.timestamp, heardNow: heardNow))
                .font(.system(size: 20))
                .foregroundStyle(.secondary)
            Image(systemName: "qrcode")
                .font(.system(size: 22, weight: .semibold))
                .foregroundStyle(.secondary)
                .opacity(isFocused ? 1 : 0)
                .accessibilityHidden(true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .frame(height: 60)
        .accessibilityElement(children: .combine)
    }

    private var thumbnail: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 8).fill(Theme.surfaceVariant)
            Image(systemName: "music.note")
                .font(.system(size: 22))
                .foregroundStyle(Theme.textTertiary)
        }
        .overlay {
            if let url = entry.thumbnailUrl.flatMap(URL.init(string:)) {
                ArtworkImage(urls: [
                    ArtworkURL.sized(url, pixels: Self.thumbnailSide * displayScale),
                ])
            }
        }
        .frame(width: Self.thumbnailSide, height: Self.thumbnailSide)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .accessibilityHidden(true)
    }
}

/// A recent song on YouTube, as a playlist's YouTube clips are shown: on
/// the left the song and "Închide", on the right a code that opens it on
/// the phone: its own video when the API has one, else the search for it
/// (`YouTubeLink.song(title:artist:youtubeUrl:)`). A song's own video also
/// opens here, in the YouTube app ("Deschide în YouTube"), which takes
/// over the sound: the radio pauses as for any other app's audio. Back
/// closes it.
struct SongOnYouTubeSheet: View {
    let song: SongEntry
    let onDismiss: () -> Void
    /// Dark over the whole screen; false in a sheet, which has its own.
    var fillsScreen = true

    @State private var youTubeStatus: YouTubeOpenStatus?
    @FocusState private var openButtonFocused: Bool

    var body: some View {
        ZStack {
            if fillsScreen {
                Color.black.opacity(0.88).ignoresSafeArea()
            }
            HStack(alignment: .center, spacing: 96) {
                details
                if let url = song.youTubeLink {
                    phoneCode(url)
                }
            }
            .padding(Theme.Spacing.xxl)
        }
        .onExitCommand(perform: onDismiss)
    }

    private var details: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            Image(systemName: "play.rectangle.on.rectangle")
                .font(.system(size: 64, weight: .semibold))
                .foregroundStyle(Theme.primaryBright)
                .accessibilityHidden(true)
            Text(song.hasYouTubeVideo ? "Deschide pe YouTube" : "Caută pe YouTube")
                .font(.system(size: 28, weight: .semibold))
                .foregroundStyle(Theme.textSecondary)
            Text(song.title)
                .font(.system(size: 48, weight: .heavy))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(2)
            if !song.artist.isEmpty {
                Text(song.artist)
                    .font(.system(size: 30))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(1)
            }
            if song.hasYouTubeVideo {
                HStack(spacing: Theme.Spacing.md) {
                    openOnTVButton
                    DoneButton(title: "Gata", action: onDismiss)
                }
                .padding(.top, Theme.Spacing.md)
                Text(youTubeStatus?.message ?? " ")
                    .font(.system(size: 22, weight: .medium))
                    .foregroundStyle(
                        youTubeStatus == .failed
                            ? Color.yellow : Theme.textSecondary
                    )
                    .lineLimit(2)
                    // Two lines held whether it says something or not, so
                    // nothing above it moves.
                    .frame(height: 60, alignment: .topLeading)
                    .animation(.easeInOut(duration: 0.25), value: youTubeStatus)
            } else {
                // Only the phone opens a search: the YouTube app on Apple
                // TV opens for a search link but shows its home, not the
                // results.
                DoneButton(isOnlyControl: true, title: "Gata", action: onDismiss)
                    .padding(.top, Theme.Spacing.md)
            }
        }
        .frame(maxWidth: 760, alignment: .leading)
    }

    /// Opens the song's own video in the YouTube app, focused first.
    private var openOnTVButton: some View {
        Button(action: openOnTV) {
            Label("Deschide în YouTube", systemImage: "arrow.up.forward.app")
                .font(.system(size: 28, weight: .semibold))
                .padding(.horizontal, Theme.Spacing.lg)
        }
        .buttonStyle(.bordered)
        .buttonBorderShape(.capsule)
        .focused($openButtonFocused)
        .task {
            // Over a screen whose control kept the focus, as DoneButton's
            // `isOnlyControl`.
            try? await Task.sleep(for: .milliseconds(50))
            openButtonFocused = true
        }
    }

    private func openOnTV() {
        youTubeStatus = .opening
        Task {
            let opened = await YouTubeLink.open(
                YouTubeLink.appURLs(forSong: song.youtubeUrl)
            )
            youTubeStatus = opened ? nil : .failed
        }
    }

    /// The code on its white plate (scanners need the contrast), without
    /// the link written out.
    private func phoneCode(_ url: URL) -> some View {
        VStack(spacing: Theme.Spacing.md) {
            QRCodeView(string: url.absoluteString)
                .frame(width: 300, height: 300)
                .padding(Theme.Spacing.lg)
                .background(.white, in: RoundedRectangle(cornerRadius: 24))
                .accessibilityLabel(song.hasYouTubeVideo
                    ? "Cod QR pentru videoclipul „\(song.title)” pe YouTube"
                    : "Cod QR pentru căutarea „\(song.title)” pe YouTube")
            Text("Scanează cu telefonul")
                .font(.system(size: 24, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
            Text(song.hasYouTubeVideo
                 ? "pentru a vedea clipul pe YouTube"
                 : "pentru a căuta melodia pe YouTube")
                .font(.system(size: 20))
                .foregroundStyle(Theme.textSecondary)
        }
        .frame(width: 348)
    }
}
