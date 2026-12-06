import SwiftUI

/// What takes focus at the top of the home screen: the buttons of the
/// station the hero shows, the one that plays (the station before it,
/// play or pause, the station after it, favorite, the full player), and
/// Settings in the top right corner, on the line of the brand.
///
/// Settings stood in that corner at first, within the focus's reach: up
/// from any button went to it, and a swipe up from a card that went on a
/// little landed on it instead of the play button. Then it stood at the
/// end of the buttons' line. Now it is back in the corner, out of the
/// focus's reach except from the last button: right from the full
/// player's button reaches it, and left or down from it comes back there.
/// Up never lands on it.
///
/// The buttons are Now Playing's round ones, without words: the name of
/// the one in focus shows under it, as there.
///
/// It is drawn over the page, not in it: the top of the page lies over
/// the scroller's upper edge, where tvOS gives focus to nothing (see
/// `HomeView`). It moves with the page all the same (`MovesWithPage`),
/// and is out of the focus's reach once a row under the first one holds
/// focus and the hero has scrolled away.
///
/// ## Focus between it and the rows
///
/// tvOS moves focus only to what stands straight ahead, and gives focus
/// that enters a focus section to the control nearest the section's
/// middle (see `RowEndFocus`): the buttons, at the left, stand over the
/// first cards only, and a section around them would send every card to
/// the last button. So a strip that draws nothing lies between the
/// buttons and the rows, as wide as the screen, and passes on the focus
/// that reaches it: up to the play button, down to the card focus left
/// the row from.
struct HomeChrome: View {
    @ObservedObject var appState: AppState
    @ObservedObject var focus: HomeFocus
    @ObservedObject var top: HomeTop
    let shelves: [StationShelf]
    /// True while a favorite is being moved along its row (see
    /// `FavoriteMove`): nothing here takes focus meanwhile, so up from
    /// the card being moved leaves it where it is.
    var isLocked = false

    let onOpenSettings: () -> Void
    let onCommand: (HomeCommand) -> Void
    /// Focus leaves the top downwards: a card of the first row takes it.
    let onLeave: () -> Void

    private enum Control: Hashable {
        case settings, previous, play, next, favorite, player
        /// The strip between the buttons and the rows.
        case bridge
    }

    @FocusState private var focused: Control?
    /// The top right corner (the full player, Settings) is within the
    /// focus's reach: Right from the last button opened it.
    @State private var cornerReachable = false
    /// The last of the controls here to hold the focus.
    @State private var lastControl: Control?

    /// The name of the button in focus, shown under it.
    @State private var focusedName: String?

    var body: some View {
        let hero = appState.homeHero(in: shelves)
        ZStack(alignment: .topLeading) {
            BrandMark()
                .padding(.leading, HomeLayout.margin)
                // On the middle of the line Settings stood in.
                .padding(.top, HomeLayout.topBarTop + 10)
            if let hero {
                favorite(for: hero.station)
                    .padding(.leading, HomeLayout.heroTextLeading)
                    .padding(.trailing, HomeLayout.margin)
                    .padding(.top, HomeLayout.heroContentTop + HomeHero.titleTop)
                buttons(for: hero.station)
                    .padding(.leading, HomeLayout.heroTextLeading)
                    .padding(.top, HomeLayout.heroControlsTop)
            }
            corner(hero: hero?.station)
            bridge
        }
        .frame(
            maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading
        )
        .opacity(isHidden ? 0 : 1)
        .accessibilityHidden(isOut)
        .animation(HomeTop.change, value: isHidden)
        .onChange(of: focused) { _, control in
            focusMoved(to: control, hasButtons: hero != nil)
        }
    }

    /// At launch, until a card has taken focus. Within the focus's reach
    /// from the start, the play button took the launch's focus, which is
    /// the first card's (the cards come on screen a moment later).
    private var isWaiting: Bool {
        !focus.hasReachedCard
    }

    /// Not drawn: at launch, and with the page scrolled where it cannot
    /// leave the screen with the page (see `HomeScroll.isReported`).
    private var isHidden: Bool {
        isWaiting || (top.isPastFirstRow && !HomeScroll.isReported)
    }

    /// Out of the focus's reach: at launch, and while the page is
    /// scrolled and all this is off the screen with the hero.
    private var isOut: Bool {
        top.isPastFirstRow || isWaiting
    }

    private var takesFocus: Bool { !isOut && !isLocked }

    // MARK: - The top right corner

    /// The full player and Settings, on the brand's line. Within the
    /// focus's reach only from the last button, by Right (or without a
    /// hero, from the cards), so up from the buttons never lands on them.
    private func corner(hero station: Station?) -> some View {
        let hasButtons = station != nil
        let reachable = !hasButtons || cornerReachable
        return HStack(alignment: .top, spacing: CircleControl.gap) {
            if let station {
                named("Deschide playerul", width: HomeLayout.heroButtonSide) {
                    CircleControl(
                        icon: "arrow.up.left.and.arrow.down.right",
                        label: "Deschide playerul",
                        isFocusable: takesFocus && reachable,
                        size: HomeLayout.heroButtonSide,
                        onFocusChange: nameFocusChanged
                    ) {
                        onCommand(.openPlayer(station))
                    }
                    .focused($focused, equals: .player)
                    .onMoveCommand { direction in
                        // Back to the buttons, down and to the left.
                        if direction == .left || direction == .down {
                            focused = .next
                        }
                    }
                }
            }
            named("Setări", width: HomeLayout.heroButtonSide) {
                CircleControl(
                    icon: "gearshape",
                    label: "Setări",
                    isFocusable: takesFocus && reachable,
                    size: HomeLayout.heroButtonSide,
                    onFocusChange: nameFocusChanged,
                    action: onOpenSettings
                )
                .focused($focused, equals: .settings)
                .onMoveCommand { direction in
                    if hasButtons, direction == .down { focused = .next }
                }
            }
        }
        .padding(.trailing, HomeLayout.margin)
        .padding(.top, HomeLayout.topBarTop)
        .frame(maxWidth: .infinity, alignment: .topTrailing)
    }

    /// Right from the last button: the corner takes the focus.
    private func reachCorner() {
        cornerReachable = true
        Task { @MainActor in
            // Focusable first: the focus engine must see it.
            try? await Task.sleep(for: .milliseconds(30))
            focused = .player
        }
    }

    // MARK: - The favorite

    /// After the station's name: the same name, hidden, puts it there
    /// (`HomeHero` leaves the room). Up from the buttons reaches it.
    private func favorite(for station: Station) -> some View {
        let isFavorite = appState.isFavorite(station)
        let name = isFavorite ? "Elimină din favorite" : "Adaugă la favorite"
        return HStack(spacing: HomeHero.favoriteGap) {
            HomeHero.title(station.title)
                .hidden()
                .accessibilityHidden(true)
            CircleControl(
                icon: isFavorite ? "heart.fill" : "heart",
                tint: isFavorite ? Theme.primary : Theme.textPrimary,
                isSelected: isFavorite,
                label: name,
                isFocusable: takesFocus,
                size: HomeLayout.heroFavoriteSide,
                onFocusChange: nameFocusChanged
            ) {
                appState.toggleFavorite(station)
            }
            .focused($focused, equals: .favorite)
            .frame(height: HomeHero.titleHeight)
            Spacer(minLength: 0)
        }
    }

    // MARK: - The hero's buttons

    /// The station before, play, the station after, as on Now Playing
    /// and on any player; then, set apart, what is not playback: the
    /// favorite and the full player.
    private func buttons(for station: Station) -> some View {
        let playback = StationCard.Playback(
            isCurrent: appState.currentStation?.id == station.id,
            isPaused: appState.isPlaybackPaused
        )
        let play = HomeHeroText.playButton(
            kind: station.kind, playback: playback
        )
        // Centred on one line: the play button is the larger one.
        return HStack(alignment: .center, spacing: CircleControl.gap) {
            named("Postul anterior", width: HomeLayout.heroButtonSide) {
                control(.previous, "backward.fill", "Postul anterior") {
                    onCommand(.skip(from: station, by: -1))
                }
            }
            named(play, width: HomeLayout.heroPlaySide) {
                CircleControl(
                    icon: "play.fill",
                    isPrimary: true,
                    systemPause: HomeHeroText.playButtonPauses(
                        kind: station.kind, playback: playback
                    ),
                    label: play,
                    isFocusable: takesFocus,
                    size: HomeLayout.heroPlaySide,
                    onFocusChange: nameFocusChanged
                ) {
                    onCommand(.playPause(station))
                }
                .focused($focused, equals: .play)
                .onMoveCommand { move($0, from: .play) }
            }
            named("Postul următor", width: HomeLayout.heroButtonSide) {
                control(.next, "forward.fill", "Postul următor") {
                    onCommand(.skip(from: station, by: 1))
                }
            }
        }
    }

    /// Up from a button: the favorite after the name, which can stand too
    /// far to the right for the focus engine to find. Right from the last
    /// one: the corner, which no other move reaches.
    private func move(_ direction: MoveCommandDirection, from control: Control) {
        switch direction {
        case .up: focused = .favorite
        case .right where control == .next: reachCorner()
        default: break
        }
    }

    private func control(
        _ control: Control,
        _ symbol: String,
        _ name: String,
        action: @escaping () -> Void
    ) -> some View {
        CircleControl(
            icon: symbol,
            label: name,
            isFocusable: takesFocus,
            size: HomeLayout.heroButtonSide,
            onFocusChange: nameFocusChanged,
            action: action
        )
        .focused($focused, equals: control)
        .onMoveCommand { move($0, from: control) }
    }

    /// A button over the room for its name, which shows while the button
    /// holds focus. As wide as the button, so the buttons stand close;
    /// the name runs past it at both sides, as no other one shows.
    private func named<Content: View>(
        _ name: String,
        width: CGFloat = CircleControl.side,
        @ViewBuilder content: () -> Content
    ) -> some View {
        VStack(spacing: 12) {
            content()
            Text(name)
                .font(.system(size: 18, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                // The button carries this name for VoiceOver.
                .accessibilityHidden(true)
                .opacity(focusedName == name ? 1 : 0)
                .animation(.easeInOut(duration: 0.18), value: focusedName)
                .frame(height: 24, alignment: .top)
        }
        .frame(width: width)
    }

    private func nameFocusChanged(_ name: String, isFocused: Bool) {
        if isFocused {
            focusedName = name
        } else {
            // The focus engine reports the loss and the next button's
            // gain together, in either order: look once both are in.
            DispatchQueue.main.async {
                if focusedName == name { focusedName = nil }
            }
        }
    }

    // MARK: - Between the buttons and the rows

    private var bridge: some View {
        Color.clear
            .frame(maxWidth: .infinity)
            .frame(height: HomeLayout.bridgeHeight)
            // From the corner too: down from it, the strip hands the focus
            // back to the buttons (`focusMoved`).
            .focusable(takesFocus)
            .focused($focused, equals: .bridge)
            .padding(.top, HomeLayout.bridgeTop)
            // Not a stop for VoiceOver: the buttons and the cards are.
            .accessibilityHidden(true)
    }

    private func focusMoved(to control: Control?, hasButtons: Bool) {
        switch control {
        case .bridge:
            if lastControl == .favorite {
                // Down from the favorite, over the buttons: to them.
                focused = .play
            } else if lastControl == .player || lastControl == .settings {
                // Down from the corner: back to the last button.
                focused = .next
            } else if focus.isOnCard {
                // Up from a card.
                focused = hasButtons ? .play : .settings
            } else {
                leave()
            }
        case .some(let control):
            lastControl = control
            if control != .player, control != .settings { cornerReachable = false }
            focus.controlsTookFocus()
            top.controlsTookFocus()
        case nil:
            break
        }
    }

    /// Down from a button: a card takes the focus.
    private func leave() {
        onLeave()
        Task {
            // Should no card take it, the strip must not keep a focus
            // nobody can see.
            try? await Task.sleep(for: .milliseconds(400))
            if focused == .bridge {
                focused = .play
            }
        }
    }
}
