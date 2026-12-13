import SwiftUI

/// A playlist's items in a row over the station page's band, in the room a
/// song's lyrics take (the user: "integrate in the above screen like lyrics
/// the video selector … i want youtube playlists to be integrated and
/// re-use the same station page"), as tvOS puts "Up Next" over its player.
/// Up from the buttons reaches the item that plays (else the first), Left
/// and Right walk the row, Down goes back to the buttons, and a click plays
/// an item, or opens a YouTube clip in the YouTube app.
struct PlaylistShelf: View {
    let heading: String
    let items: [PlaylistItem]
    /// The item that plays; -1 for none.
    let currentIndex: Int
    let isPlaying: Bool
    let isFocusable: Bool
    /// Beside the heading: a clip opening in YouTube, or that it did not.
    var status: YouTubeOpenStatus? = nil
    /// Changed to give the focus to the item that plays, else the first.
    var refocus: Int = 0
    /// Whether one of its items holds the focus.
    var onHoldsFocus: (Bool) -> Void = { _ in }
    let onSelect: (Int) -> Void

    @FocusState private var focusedItem: Int?

    static let cardWidth: CGFloat = 256
    static let cardHeight: CGFloat = 144
    private static let cardGap: CGFloat = 40
    /// Room above and under the cards for the focused one's lift, which
    /// the row would cut off.
    private static let liftRoom: CGFloat = 24

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: Theme.Spacing.md) {
                PlaylistHeading(text: heading)
                if let status {
                    Text(status.message)
                        .font(.system(size: 20, weight: .medium))
                        .foregroundStyle(status == .failed ? Color.yellow : Theme.textSecondary)
                        .transition(.opacity)
                }
            }
            .animation(.easeInOut(duration: 0.25), value: status)
            ScrollViewReader { proxy in
                ScrollView(.horizontal, showsIndicators: false) {
                    LazyHStack(alignment: .top, spacing: Self.cardGap) {
                        ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
                            card(item, at: index)
                        }
                    }
                    .padding(.vertical, Self.liftRoom)
                }
                .scrollClipDisabled()
                // As tall as the cards: a horizontal scroller takes all the
                // height it is offered, and the row stood at the screen's top.
                .fixedSize(horizontal: false, vertical: true)
                .onAppear { proxy.scrollTo(currentId, anchor: .leading) }
                .onChange(of: currentIndex) { _, _ in
                    // The focused card stays in view: only a row the
                    // listener is not in follows the item that plays.
                    guard focusedItem == nil else { return }
                    withAnimation(.easeInOut(duration: 0.25)) {
                        proxy.scrollTo(currentId, anchor: .leading)
                    }
                }
            }
            .focusSection()
            .defaultFocus($focusedItem, currentId ?? items.first?.id, priority: .userInitiated)
        }
        // Legible over the picture, as the band's lines are.
        .shadow(color: .black.opacity(0.6), radius: 10)
        .onChange(of: refocus) { _, _ in
            focusedItem = currentId ?? items.first?.id
        }
        .onChange(of: focusedItem) { _, item in onHoldsFocus(item != nil) }
    }

    private var currentId: Int? {
        items.indices.contains(currentIndex) ? items[currentIndex].id : nil
    }

    private func card(_ item: PlaylistItem, at index: Int) -> some View {
        let isCurrent = index == currentIndex
        let isFocused = focusedItem == item.id
        return VStack(alignment: .leading, spacing: 14) {
            Button { onSelect(index) } label: {
                ShelfPicture(item: item, isCurrent: isCurrent, isPlaying: isPlaying)
                    .frame(width: Self.cardWidth, height: Self.cardHeight)
            }
            .buttonStyle(.card)
            .focused($focusedItem, equals: item.id)
            .disabled(!isFocusable)
            .accessibilityLabel(item.title)
            .accessibilityValue(
                isCurrent ? (isPlaying ? "Se redă acum" : "În pauză") : item.kindAndLength
            )
            .accessibilityAddTraits(isCurrent ? .isSelected : [])
            VStack(alignment: .leading, spacing: 2) {
                Text(item.title)
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(isFocused || isCurrent ? Theme.textPrimary : Theme.textSecondary)
                Text(item.kindAndLength)
                    .font(.system(size: 18))
                    .foregroundStyle(Theme.textTertiary)
            }
            .lineLimit(1)
            .frame(width: Self.cardWidth, alignment: .leading)
            .accessibilityHidden(true)
        }
    }
}

/// An item's picture, 16:9; the item that plays marked with moving bars
/// (a pause while paused) and a pink edge.
private struct ShelfPicture: View {
    let item: PlaylistItem
    let isCurrent: Bool
    let isPlaying: Bool

    @Environment(\.displayScale) private var displayScale

    var body: some View {
        ZStack {
            Theme.surfaceVariant
            Image(systemName: item.symbolName)
                .font(.system(size: 34))
                .foregroundStyle(Theme.textTertiary)
            if let url = item.thumbnailUrl.flatMap(URL.init(string:)) {
                ArtworkImage(urls: [
                    ArtworkURL.sized(url, pixels: PlaylistShelf.cardWidth * displayScale),
                ])
            }
        }
        .overlay(alignment: .bottomLeading) {
            if isCurrent { playingSign }
        }
        .overlay {
            if isCurrent {
                RoundedRectangle(cornerRadius: 12)
                    .strokeBorder(Theme.primary, lineWidth: 4)
            }
        }
    }

    private var playingSign: some View {
        Group {
            if isPlaying {
                PlayingBars(isPlaying: true, height: 20)
            } else {
                Image(systemName: "pause.fill")
                    .font(.system(size: 18, weight: .bold))
            }
        }
        .foregroundStyle(.white)
        .padding(10)
        .background(Circle().fill(Theme.primary))
        .padding(12)
    }
}

/// Where opening a clip in the YouTube app stands.
enum YouTubeOpenStatus {
    case opening
    /// No form of the link opened it: YouTube is not installed, or took
    /// none of them.
    case failed

    var message: String {
        switch self {
        case .opening: "Se deschide în YouTube…"
        case .failed: "Nu am putut deschide YouTube. Instalează aplicația din App Store."
        }
    }
}

extension PlaylistItem {
    /// "Video · 0:52", "Audio · 6:12", or the kind alone while the
    /// length is unknown.
    var kindAndLength: String {
        guard let seconds = durationSeconds, seconds > 0 else { return kindName }
        return "\(kindName) · \(PlaybackTime.format(Double(seconds)))"
    }

    private var kindName: String {
        switch type.lowercased() {
        case "video": "Video"
        case "audio": "Audio"
        case "youtube": "Se deschide în YouTube"
        case "youtube_playlist": "Playlist · se deschide în YouTube"
        default: "Clip"
        }
    }

    /// Its placeholder picture's symbol, until or unless it has one.
    var symbolName: String {
        if isYouTube { return "play.rectangle.fill" }
        return isVideo ? "film" : "music.note"
    }
}

/// The name over a playlist's items.
struct PlaylistHeading: View {
    let text: String

    var body: some View {
        Text(text)
            .font(.system(size: 22, weight: .bold))
            .foregroundStyle(Theme.textSecondary)
            .accessibilityAddTraits(.isHeader)
    }
}
