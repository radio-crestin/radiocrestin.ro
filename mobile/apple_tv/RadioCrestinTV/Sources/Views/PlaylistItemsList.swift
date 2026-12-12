import SwiftUI

/// A playlist station's items, listed under its player's controls. Up and
/// down move between them, a press plays one at once, and left or right
/// moves to the station before or after, another playlist included.
///
/// The YouTube-only playlist lists its clips the same way; there a press
/// opens one in the YouTube app, and left or right stay on the page (it
/// passes no station handlers).
struct PlaylistItemsList: View {
    /// Nil where the page draws the heading itself (`PlaylistHeading`).
    var heading: String? = "Playlist"
    let stationId: Int
    let items: [PlaylistItem]
    /// The item that plays; -1 for none.
    let currentIndex: Int
    let isPlaying: Bool
    /// Rows shown at once; the list scrolls past them. A half row peeks
    /// under the last one, so the list shows it goes on.
    var visibleRows: CGFloat = 4.5
    let onPlay: (Int) -> Void
    /// What a press does, for the long-press menu.
    var playLabel = "Redă"
    var playSymbol = "play.fill"
    /// Plays the current item from its start; the menu offers it on the
    /// current row when set.
    var onRestart: (() -> Void)? = nil
    /// Left and right in the list; without them they move nowhere.
    var onPrevStation: (() -> Void)? = nil
    var onNextStation: (() -> Void)? = nil
    /// Any move of the focus in the list: keeps the video overlay up.
    var onFocusMove: () -> Void = {}
    /// Whether a row holds the focus (not while its menu is open).
    var onHoldsFocus: (Bool) -> Void = { _ in }
    /// The item the focus moved to (not called when it leaves the list).
    var onFocusItem: (PlaylistItem) -> Void = { _ in }
    /// Set when left or right in the list moved to another station: the
    /// next station's list, here or in another layout, takes the focus
    /// on its current item, so the next press moves on again.
    var carriesFocus: Binding<Bool> = .constant(false)
    /// Changed to give the focus back to the item that plays, as the
    /// controls come back from the resting screen.
    var refocus: Int = 0

    @FocusState private var focusedItem: Int?

    static let rowHeight: CGFloat = 76
    private static let rowSpacing: CGFloat = 8
    /// Room around the rows for the focused one's lift, which a scroll
    /// view would cut off.
    private static let focusRoom: CGFloat = 18

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
            if let heading { PlaylistHeading(text: heading) }
            ScrollViewReader { proxy in
                ScrollView(.vertical, showsIndicators: false) {
                    LazyVStack(spacing: Self.rowSpacing) {
                        ForEach(Array(items.enumerated()), id: \.element.id) {
                            index, item in
                            row(item, at: index)
                        }
                    }
                    .padding(Self.focusRoom)
                }
                .frame(height: listHeight)
                .onAppear { proxy.scrollTo(currentId, anchor: .center) }
                .onChange(of: currentIndex) { _, _ in
                    // The focused row stays in view: only a list the
                    // listener is not in follows the item that plays.
                    guard focusedItem == nil else { return }
                    withAnimation(.easeInOut(duration: 0.25)) {
                        proxy.scrollTo(currentId, anchor: .center)
                    }
                }
            }
            // Down from the controls lands on the item that plays, not on
            // whichever row lies under the focused button.
            .focusSection()
            .defaultFocus($focusedItem, currentId, priority: .userInitiated)
            // The rows line up with the column; their room hangs outside.
            .padding(.horizontal, -Self.focusRoom)
        }
        .onChange(of: focusedItem) { _, id in
            onHoldsFocus(id != nil)
            onFocusMove()
            if let item = items.first(where: { $0.id == id }) {
                onFocusItem(item)
            }
        }
        .onChange(of: stationId) { _, _ in takeCarriedFocus() }
        .onChange(of: refocus) { _, _ in
            Task { @MainActor in
                // Once the resting screen's own focus target has gone.
                try? await Task.sleep(nanoseconds: 120_000_000)
                focusedItem = currentId ?? items.first?.id
            }
        }
        .onAppear(perform: takeCarriedFocus)
    }

    private var currentId: Int? {
        items.indices.contains(currentIndex) ? items[currentIndex].id : nil
    }

    private var listHeight: CGFloat {
        let rows = min(CGFloat(items.count), visibleRows)
        return rows * (Self.rowHeight + Self.rowSpacing) - Self.rowSpacing
            + 2 * Self.focusRoom
    }

    private func row(_ item: PlaylistItem, at index: Int) -> some View {
        let isCurrent = index == currentIndex
        // The system's bordered button, as Apple's own lists: it lifts and
        // lights in focus; the item that plays is tinted pink.
        return Button { onPlay(index) } label: {
            PlaylistItemRow(
                item: item,
                position: index + 1,
                isCurrent: isCurrent,
                isPlaying: isPlaying,
                isFocused: focusedItem == item.id
            )
        }
        .buttonStyle(.bordered)
        .buttonBorderShape(.roundedRectangle(radius: 14))
        .tint(isCurrent ? Theme.primary : nil)
        .focused($focusedItem, equals: item.id)
        // Click and hold, as in Apple's apps.
        .contextMenu { menu(at: index) }
        .onMoveCommand(perform: switchStation)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(item.title)
        .accessibilityValue(
            isCurrent ? (isPlaying ? "Se redă acum" : "În pauză") : item.kindAndLength
        )
        .accessibilityAddTraits(isCurrent ? [.isButton, .isSelected] : .isButton)
        .accessibilityAction(.default) { onPlay(index) }
        .id(item.id)
    }

    @ViewBuilder
    private func menu(at index: Int) -> some View {
        if index == currentIndex, let onRestart {
            Button(action: onRestart) {
                Label("Redă de la început", systemImage: "backward.end.fill")
            }
        } else {
            Button { onPlay(index) } label: {
                Label(playLabel, systemImage: playSymbol)
            }
        }
    }

    private func switchStation(_ direction: MoveCommandDirection) {
        let step = switch direction {
        case .left: onPrevStation
        case .right: onNextStation
        default: nil as (() -> Void)?
        }
        guard let step else { return }
        carriesFocus.wrappedValue = true
        step()
    }

    private func takeCarriedFocus() {
        guard carriesFocus.wrappedValue else { return }
        Task { @MainActor in
            // The new rows must be on screen before one can take focus,
            // and this comes after the layouts seat it on play/pause
            // (40-50 ms), so the list keeps it.
            try? await Task.sleep(nanoseconds: 120_000_000)
            focusedItem = currentId ?? items.first?.id
            carriesFocus.wrappedValue = false
        }
    }
}

/// One item: its place or the playing mark, its picture, its title, and
/// whether it is a video or audio and how long.
private struct PlaylistItemRow: View {
    let item: PlaylistItem
    let position: Int
    let isCurrent: Bool
    let isPlaying: Bool
    let isFocused: Bool

    @Environment(\.displayScale) private var displayScale

    private static let thumbnailSide: CGFloat = 56

    var body: some View {
        HStack(spacing: Theme.Spacing.md) {
            marker
                .frame(width: 36)
            thumbnail
            VStack(alignment: .leading, spacing: 2) {
                Text(item.title)
                    .font(.system(size: 24, weight: .semibold))
                    .foregroundStyle(isFocused ? .black : Theme.textPrimary)
                    .lineLimit(1)
                Text(item.kindAndLength)
                    .font(.system(size: 20))
                    .foregroundStyle(
                        isFocused ? Color.black.opacity(0.6) : Theme.textSecondary
                    )
                    .lineLimit(1)
            }
            Spacer(minLength: 0)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .frame(height: Self.contentHeight)
    }

    /// The row inside the platter the system draws around it, which
    /// brings it to `PlaylistItemsList.rowHeight`.
    private static let contentHeight: CGFloat = 60


    /// The item that plays shows moving bars (or a pause while paused) in
    /// place of its number.
    @ViewBuilder
    private var marker: some View {
        if isCurrent && isPlaying {
            PlayingBars(isPlaying: true, height: 22)
        } else if isCurrent {
            Image(systemName: "pause.fill")
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(Theme.primaryBright)
        } else {
            Text("\(position)")
                .font(.system(size: 22, weight: .semibold))
                .monospacedDigit()
                .foregroundStyle(isFocused ? Color.black.opacity(0.5) : Theme.textTertiary)
        }
    }

    private var thumbnail: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 8)
                .fill(Theme.surfaceVariant)
            Image(systemName: item.symbolName)
                .font(.system(size: 22))
                .foregroundStyle(Theme.textTertiary)
        }
        .overlay {
            if let url = item.thumbnailUrl.flatMap(URL.init(string:)) {
                ArtworkImage(urls: [
                    ArtworkURL.sized(
                        url, pixels: Self.thumbnailSide * displayScale
                    ),
                ])
            }
        }
        .frame(width: Self.thumbnailSide, height: Self.thumbnailSide)
        .clipShape(RoundedRectangle(cornerRadius: 8))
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
