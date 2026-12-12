import SwiftUI

/// "Melodii recente": the station's last songs, listed as a playlist's
/// items are (`PlaylistItemsList`). Up and down move among them; a press
/// on one opens a code that finds it on YouTube from the phone.
struct RecentSongsList: View {
    let entries: [SongEntry]
    /// The broadcast moment the listener hears; the times count back from
    /// it (see `HeardClock`).
    let heardNow: (Date) -> Date
    let onOpen: (SongEntry) -> Void

    /// Rows shown at once; a half row peeks under the last one, so the
    /// list shows it goes on.
    private static let visibleRows: CGFloat = 3.5
    private static let rowSpacing: CGFloat = 8
    /// Room around the rows for the focused one's lift.
    private static let focusRoom: CGFloat = 18
    /// How often the times are worked out again.
    private static let ageRefresh: TimeInterval = 10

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
                            .buttonStyle(.bordered)
                            .buttonBorderShape(.roundedRectangle(radius: 14))
                            .accessibilityHint("Arată codul QR pentru căutarea melodiei pe YouTube")
                        }
                    }
                    .padding(Self.focusRoom)
                }
                .frame(height: listHeight)
            }
            .focusSection()
            // The rows line up with the column; their room hangs outside.
            .padding(.horizontal, -Self.focusRoom)
        }
    }

    private var listHeight: CGFloat {
        let rows = min(CGFloat(entries.count), Self.visibleRows)
        return rows * (PlaylistItemsList.rowHeight + Self.rowSpacing)
            - Self.rowSpacing + 2 * Self.focusRoom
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
