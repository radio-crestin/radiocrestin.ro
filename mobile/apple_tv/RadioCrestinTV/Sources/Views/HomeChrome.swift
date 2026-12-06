import SwiftUI

/// What takes focus at the top of the home screen: the buttons of the
/// station the hero shows, the one that plays (the station before it,
/// play or pause, the station after it), and the full player and Settings
/// in the top right corner, on the line of the brand.
///
/// The corner is out of the focus's reach until a button asks for it: up
/// from any of them, or right from the last one. Within reach all the
/// time, a swipe up from a card that went on a little landed on Settings
/// instead of the play button. Left or down from the corner comes back.
///
/// The buttons are Now Playing's round ones, without words. The favorite
/// is on the cards (their menu), not here.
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
        case settings, previous, play, next, player
        /// The strip between the buttons and the rows.
        case bridge
    }

    @FocusState private var focused: Control?
    /// The top right corner (the full player, Settings) is within the
    /// focus's reach: Right from the last button opened it.
    @State private var cornerReachable = false
    /// The last of the controls here to hold the focus.
    @State private var lastControl: Control?

    var body: some View {
        let hero = appState.homeHero(in: shelves)
        ZStack(alignment: .topLeading) {
            BrandMark()
                .padding(.leading, HomeLayout.margin)
                // On the middle of the line Settings stood in.
                .padding(.top, HomeLayout.topBarTop + 10)
            if let hero {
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
    /// focus's reach once a button asks for it (or without a hero, from
    /// the cards).
    private func corner(hero station: Station?) -> some View {
        let hasButtons = station != nil
        let reachable = !hasButtons || cornerReachable
        return HStack(alignment: .top, spacing: CircleControl.gap) {
            if let station {
                slot(width: HomeLayout.cornerButtonSide) {
                    CircleControl(
                        icon: "arrow.up.left.and.arrow.down.right",
                        label: "Deschide playerul",
                        isFocusable: takesFocus && reachable,
                        size: HomeLayout.cornerButtonSide,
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
            slot(width: HomeLayout.cornerButtonSide) {
                CircleControl(
                    icon: "gearshape",
                    label: "Setări",
                    isFocusable: takesFocus && reachable,
                    size: HomeLayout.cornerButtonSide,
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

    /// Up from a button, or right from the last: the corner takes the focus.
    private func reachCorner() {
        cornerReachable = true
        Task { @MainActor in
            // Focusable first: the focus engine must see it.
            try? await Task.sleep(for: .milliseconds(30))
            focused = .player
        }
    }

    // MARK: - The hero's buttons

    /// The station before, play, the station after, as on Now Playing
    /// and on any player.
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
            slot(width: HomeLayout.heroButtonSide) {
                control(.previous, "backward.fill", "Postul anterior") {
                    onCommand(.skip(from: station, by: -1))
                }
            }
            slot(width: HomeLayout.heroPlaySide) {
                CircleControl(
                    icon: "play.fill",
                    isPrimary: true,
                    systemPause: HomeHeroText.playButtonPauses(
                        kind: station.kind, playback: playback
                    ),
                    label: play,
                    isFocusable: takesFocus,
                    size: HomeLayout.heroPlaySide
                ) {
                    onCommand(.playPause(station))
                }
                .focused($focused, equals: .play)
                .onMoveCommand { move($0, from: .play) }
            }
            slot(width: HomeLayout.heroButtonSide) {
                control(.next, "forward.fill", "Postul următor") {
                    onCommand(.skip(from: station, by: 1))
                }
            }
        }
    }

    /// Up from a button, or right from the last one: the corner, which no
    /// other move reaches.
    private func move(_ direction: MoveCommandDirection, from control: Control) {
        switch direction {
        case .up: reachCorner()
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
            action: action
        )
        .focused($focused, equals: control)
        .onMoveCommand { move($0, from: control) }
    }

    /// A button in its place on the line, without a name under it.
    private func slot<Content: View>(
        width: CGFloat = CircleControl.side,
        @ViewBuilder content: () -> Content
    ) -> some View {
        content().frame(width: width)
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
            if lastControl == .player || lastControl == .settings {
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
