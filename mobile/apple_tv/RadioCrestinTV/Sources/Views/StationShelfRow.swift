import SwiftUI

/// One row of the home screen: its title over the stations, which scroll
/// sideways. Or one line of the grid at the end of the page (see
/// `StationShelf.isGrid`): the first line has the grid's title, the
/// others none, and stand closer under the line before.
///
/// Focus moves between rows as the cards stand: down from a row's second
/// card is the next row's second card. A row that ends on screen ("Copii",
/// four stations) has no card under the seventh of the row above: focus
/// moving into the room after its last card goes to that card (see
/// `RowEndFocus`).
///
/// A row without stations ("Favorite" before the first one is added)
/// takes no room. It stays mounted, so the last favorite, removed from
/// its menu, can stay in place until the menu has closed.
///
/// ## Moving a favorite
///
/// "Mută", in the menu of a card of "Favorite", takes the card up (see
/// `FavoriteMove`): left and right carry it among the others, a press
/// leaves it there, Back puts it back. Meanwhile no other card of the
/// screen takes focus, so the remote's arrows find nothing to move the
/// focus to and reach the card as move commands.
struct StationShelfRow: View {
    /// The row, or the grid's line as a row of its own.
    let shelf: StationShelf
    /// False for a grid's lines after the first.
    var showsTitle = true
    let appState: AppState

    /// The favorite being moved along "Favorite", if any. That row
    /// starts and ends the move; every row keeps its other cards out of
    /// the focus's reach meanwhile.
    @Binding var move: FavoriteMove?

    /// Moves focus to one of the row's cards, e.g. the card Now Playing
    /// was opened from once it closes.
    let focusRequest: CardFocusRequest?

    /// The screen's focus scope, and whether this row's first card is the
    /// one that takes focus when the screen opens.
    let focusScope: Namespace.ID
    let holdsDefaultFocus: Bool

    /// A station was picked, among the row's stations as shown.
    let onSelect: (Station) -> Void
    let onFocus: (Station) -> Void
    /// The card holding focus left the row, and no card is left in it to
    /// take the focus over.
    let onEmptied: () -> Void
    /// Up from a card: the first row hands the focus back to the player,
    /// which stands far over it, faded behind the page.
    var onUp: (() -> Void)? = nil

    /// The card the click-and-hold menu took out of the row (a station
    /// removed from "Favorite"), kept in its place until the menu has
    /// closed. Removed at once, it left the menu nothing to give focus
    /// back to, and no card showed focus.
    @State private var leavingCard: LeavingCard?

    /// The latest request to move focus: `focusRequest`, or the one that
    /// hands focus from `leavingCard` to the card taking its place.
    @State private var cardFocus: CardFocusRequest?

    /// Whether the card being moved has held focus since the move began.
    /// A move begins in the card's menu, which holds the focus then.
    @State private var moveHeldFocus = false

    /// The card a move just carried, which a long row scrolls after.
    @State private var carried: CarriedCard?

    var body: some View {
        let shown = shownStations
        // Read here, not in the cards: they are built later, as they
        // come on screen, and a row that read it only there (every row
        // but "Favorite") was not drawn again when a move began, so its
        // cards went on taking focus.
        let move = move
        Group {
            if shown.isEmpty {
                Color.clear.frame(height: 0)
            } else {
                VStack(alignment: .leading, spacing: HomeLayout.titleGap) {
                    if showsTitle {
                        title(showsMoveHint: move != nil)
                            .frame(height: HomeLayout.titleHeight)
                            .padding(.horizontal, HomeLayout.margin)
                    }
                    cards(shown, move: move)
                }
                .padding(.top, HomeLayout.rowTopInset)
                .padding(.bottom, HomeLayout.rowBottomInset)
                .frame(maxWidth: .infinity, alignment: .leading)
                .overlay(alignment: .topTrailing) {
                    rowEnd(after: shown, takesFocus: move == nil)
                }
            }
        }
        .onChange(of: focusRequest) { _, request in
            if request?.shelf == shelf.id {
                cardFocus = request
            }
        }
        // The card being moved left the row (the catalog no longer lists
        // its station): the other cards must take focus again.
        .onChange(of: holdsMovedCard(shown, move)) { _, holds in
            if !holds { self.move = nil }
        }
    }

    /// False when a favorite is being moved and "Favorite" does not show
    /// it.
    private func holdsMovedCard(
        _ shown: [Station],
        _ move: FavoriteMove?
    ) -> Bool {
        guard shelf.id == .favorites, let move else { return true }
        return shown.contains { $0.id == move.stationId }
    }

    private func title(showsMoveHint: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 28) {
            HStack(spacing: 12) {
                if let icon = Self.titleIcon(for: shelf.id) {
                    Image(systemName: icon.symbol)
                        .font(.system(size: 26))
                        .foregroundStyle(icon.tint)
                        .accessibilityHidden(true)
                }
                Text(shelf.title)
                    .font(.system(size: 31, weight: .bold))
                    .foregroundStyle(Theme.textPrimary)
            }
            .accessibilityAddTraits(.isHeader)
            if shelf.id == .favorites {
                moveHint(shows: showsMoveHint)
            }
        }
    }

    /// The sign before a row's title: Favorite's heart, "Pentru tine"'s
    /// sparkles (the phone's icon for that order).
    static func titleIcon(for shelf: StationShelf.ID) -> (symbol: String, tint: Color)? {
        switch shelf {
        case .favorites: ("heart.fill", Theme.primary)
        case .forYou: ("sparkles", Theme.recommended)
        default: nil
        }
    }

    /// What the remote does while a favorite is being moved, next to
    /// the row's title: nothing else on screen tells how to leave the
    /// card or how to give the move up.
    private func moveHint(shows: Bool) -> some View {
        Text(Self.moveHintText)
            .font(.system(size: 23, weight: .medium))
            .foregroundStyle(Theme.textSecondary)
            .lineLimit(1)
            .opacity(shows ? 1 : 0)
            .animation(Self.hintChange, value: shows)
            .accessibilityHidden(!shows)
    }

    private func cards(_ shown: [Station], move: FavoriteMove?) -> some View {
        ScrollViewReader { proxy in
            ScrollView(.horizontal) {
                LazyHStack(alignment: .top, spacing: HomeLayout.tileSpacing) {
                    ForEach(shown) { station in
                        card(
                            station,
                            isFirst: station.id == shown.first?.id,
                            move: move
                        )
                    }
                }
                .padding(.horizontal, HomeLayout.margin)
            }
            .frame(height: StationCard.height(width: HomeLayout.tileSide))
            // The focused card's artwork is lifted out of the row's
            // bounds, with its shadow, and its caption moves down with it.
            .scrollClipDisabled()
            // The system scrolls a row after the focus, which does not
            // move with a card being carried: a row longer than the
            // screen is scrolled after the card here, once the card has
            // come to rest. Scrolled while the cards were still changing
            // places, the card lost the focus, and with every other card
            // out of its reach nothing held it.
            .task(id: carried) {
                guard let carried,
                      shown.count > HomeLayout.cardsPerLine
                else { return }
                try? await Task.sleep(for: Self.rest)
                guard !Task.isCancelled else { return }
                withAnimation(Self.carrying) {
                    proxy.scrollTo(carried.stationId, anchor: .center)
                }
            }
        }
    }

    /// Over the room a row that ends on screen leaves after its last
    /// card, in the line of the row's title (for a line without one,
    /// in the inset over its cards): focus moving up or down through
    /// that room lands here and goes on to the last card.
    @ViewBuilder
    private func rowEnd(
        after shown: [Station],
        takesFocus: Bool
    ) -> some View {
        let room = HomeLayout.roomAfter(cards: shown.count)
        if room > 0, let last = shown.last {
            RowEndFocus(takesFocus: takesFocus) {
                cardFocus = CardFocusRequest(
                    shelf: shelf.id, stationId: last.id
                )
            }
            .frame(
                width: room,
                height: HomeLayout.rowTopInset
                    + (showsTitle ? HomeLayout.titleHeight : 0)
            )
        }
    }

    private func card(
        _ station: Station,
        isFirst: Bool,
        move: FavoriteMove?
    ) -> some View {
        let isFavorite = appState.isFavorite(station)
        let isMoving = shelf.id == .favorites
            && move?.stationId == station.id
        let carry: ((MoveCommandDirection) -> Void)? = isMoving
            ? { direction in remoteMoved(direction, on: station) }
            : onUp.map { up in { direction in if direction == .up { up() } } }
        let giveUp: (() -> Void)? = isMoving ? { giveUpMove() } : nil
        return StationCard(
            station: station,
            playback: .init(
                isCurrent: appState.currentStation?.id == station.id,
                isPaused: appState.isPlaybackPaused
            ),
            isFavorite: isFavorite,
            moveSides: isMoving ? moveSides(of: station) : nil,
            // A press leaves the card being moved where it stands.
            onSelect: { isMoving ? endMove() : onSelect(station) }
        )
        .frame(width: HomeLayout.tileSide)
        .modifier(FocusOnRequest(
            stationId: station.id,
            request: cardFocus,
            onFocus: {
                cardDidTakeFocus(station)
                onFocus(station)
            }
        ))
        // Without it the focus engine starts at the first focusable view
        // on screen, one of the buttons over the rows. Always applied,
        // with a flag: a modifier that came and went would make a new
        // view of the card, and a card remade under the focus loses it.
        .prefersDefaultFocus(isFirst && holdsDefaultFocus, in: focusScope)
        .onMoveCommand(perform: carry)
        .onExitCommand(perform: giveUp)
        // Click and hold, as in Apple's apps: the station joins or leaves
        // the favorites without tuning to it, so what plays goes on.
        .contextMenu { menu(for: station, isFavorite: isFavorite) }
        // The remote's arrows move VoiceOver's own focus: its users move
        // a favorite with these actions instead.
        .accessibilityActions { moveActions(for: station) }
        // While a favorite is being moved, only its card takes focus.
        // Around the menu too, which takes focus for the card.
        .disabled(move != nil && !isMoving)
    }

    @ViewBuilder
    private func menu(for station: Station, isFavorite: Bool) -> some View {
        if isBeingMoved(station) {
            moveMenu
        } else {
            stationMenu(for: station, isFavorite: isFavorite)
        }
    }

    /// The menu of the card being moved: the two ways out of the move,
    /// which the remote's press and its Back button give too.
    @ViewBuilder
    private var moveMenu: some View {
        Button {
            endMove()
        } label: {
            Label("Lasă aici", systemImage: "checkmark")
        }
        Button {
            giveUpMove()
        } label: {
            Label("Pune înapoi", systemImage: "arrow.uturn.backward")
        }
        Button {} label: {
            Label("Închide", systemImage: "xmark")
        }
    }

    @ViewBuilder
    private func stationMenu(
        for station: Station,
        isFavorite: Bool
    ) -> some View {
        if shelf.id == .favorites {
            if shelf.stations.count > 1 {
                Button {
                    beginMove(station)
                } label: {
                    Label("Mută", systemImage: "arrow.left.arrow.right")
                }
            }
            if shelf.stations.first?.id != station.id {
                Button {
                    carry(station, by: -shelf.stations.count)
                } label: {
                    Label(
                        "Mută pe primul loc",
                        systemImage: "arrow.left.to.line"
                    )
                }
            }
        }
        Button {
            toggleFavorite(station)
        } label: {
            Label(
                isFavorite
                    ? "Elimină din favorite"
                    : "Adaugă la favorite",
                systemImage: isFavorite ? "heart.slash" : "heart"
            )
        }
        // The remote's Back button closes the menu, which nothing on
        // screen tells: a listener who held the button a moment too long
        // saw one choice, and no way out but to take it.
        Button {} label: {
            Label("Închide", systemImage: "xmark")
        }
    }

    // MARK: - Moving a favorite

    private func isBeingMoved(_ station: Station) -> Bool {
        shelf.id == .favorites && move?.stationId == station.id
    }

    private func moveSides(of station: Station) -> StationCard.MoveSides {
        StationCard.MoveSides(
            left: shelf.stations.first?.id != station.id,
            right: shelf.stations.last?.id != station.id
        )
    }

    @ViewBuilder
    private func moveActions(for station: Station) -> some View {
        if shelf.id == .favorites {
            let sides = moveSides(of: station)
            if sides.left {
                Button("Mută la stânga") { carry(station, by: -1) }
            }
            if sides.right {
                Button("Mută la dreapta") { carry(station, by: 1) }
            }
        }
    }

    /// "Mută", in the card's menu. The menu holds the focus and gives it
    /// back to the card as it closes. Should the card not get it, the
    /// move ends: with every other card out of the focus's reach,
    /// nothing on screen could take focus.
    ///
    /// The move does not end when the card loses focus later: a press
    /// of up or down, which finds nothing to go to, makes the card
    /// report a loss for a moment, and ending the move on it let the
    /// focus go on to the row below.
    private func beginMove(_ station: Station) {
        moveHeldFocus = false
        move = FavoriteMove(
            stationId: station.id,
            original: appState.favorites.slugs
        )
        Task {
            try? await Task.sleep(for: Self.focusReturn)
            if isBeingMoved(station), !moveHeldFocus {
                move = nil
            }
        }
    }

    /// A press on the card being moved: it stays where it stands.
    private func endMove() {
        move = nil
    }

    /// Back: the favorites stand again as they did before the move.
    private func giveUpMove() {
        guard let given = move else { return }
        withAnimation(Self.carrying) {
            appState.restoreFavoriteOrder(given.original)
        }
        move = nil
        carried = CarriedCard(stationId: given.stationId)
    }

    /// The remote's left and right carry the card; up and down find
    /// nothing to go to, and leave it.
    private func remoteMoved(
        _ direction: MoveCommandDirection,
        on station: Station
    ) {
        switch direction {
        case .left: carry(station, by: -1)
        case .right: carry(station, by: 1)
        default: break
        }
    }

    private func carry(_ station: Station, by step: Int) {
        var moved = false
        withAnimation(Self.carrying) {
            moved = appState.moveFavorite(station, by: step)
        }
        guard moved else { return }
        carried = CarriedCard(stationId: station.id)
        let shown = appState.displayedStations(in: .favorites)
        if let index = shown.firstIndex(where: { $0.id == station.id }) {
            AccessibilityNotification.Announcement(
                "Locul \(index + 1) din \(shown.count)"
            ).post()
        }
    }

    static let moveHintText =
        "Stânga / dreapta mută postul  ·  Apasă ca să îl lași"
        + "  ·  Înapoi anulează"

    /// A card going to its new place, and the others making room.
    private static let carrying: Animation = .easeInOut(duration: 0.25)

    private static let hintChange: Animation = .easeInOut(duration: 0.2)

    /// How long a carried card rests before a long row scrolls after
    /// it: the cards have changed places by then.
    private static let rest: Duration = .milliseconds(350)

    /// How long the card's menu may take to close and give the focus
    /// back before a move is given up as lost.
    private static let focusReturn: Duration = .seconds(2)

    // MARK: - A card leaving the row

    /// The row's stations, with the card leaving it still in its place.
    private var shownStations: [Station] {
        let stations = shelf.stations
        guard let leavingCard,
              !stations.contains(where: { $0.id == leavingCard.station.id })
        else { return stations }
        var shown = stations
        shown.insert(
            leavingCard.station,
            at: min(leavingCard.index, shown.count)
        )
        return shown
    }

    private func toggleFavorite(_ station: Station) {
        leavingCard = shelf.stations.firstIndex { $0.id == station.id }
            .map { LeavingCard(station: station, index: $0) }
        appState.toggleFavorite(station)
    }

    /// A card took focus: the menu has closed and given it back to the
    /// card it opened from, or the listener moved on. A card leaving the
    /// row goes now; when it is the one holding focus, the card taking
    /// its place gets focus, as when Now Playing closes. The row's last
    /// card has none to take its place: the screen then picks one.
    private func cardDidTakeFocus(_ station: Station) {
        if isBeingMoved(station) { moveHeldFocus = true }
        guard let leaving = leavingCard else { return }
        leavingCard = nil
        let stations = shelf.stations
        guard leaving.station.id == station.id,
              !stations.contains(where: { $0.id == station.id })
        else { return }
        guard let target = StationOrder.focusTarget(
            openedId: station.id,
            openedIndex: leaving.index,
            in: stations.map(\.id)
        ) else {
            onEmptied()
            return
        }
        cardFocus = CardFocusRequest(shelf: shelf.id, stationId: target)
    }
}

/// Takes focus for the empty room after a row's last card, and passes it
/// on at once (`onFocus` gives it to that card). It draws nothing.
///
/// tvOS moves focus only to what stands straight ahead: without it, down
/// from the seventh card of a row did nothing over a row of four. A focus
/// section is the usual answer, and was the first one here, but tvOS gives
/// focus that enters a section to the card nearest the section's middle:
/// with the row as a section, down from a row's first card went to the
/// fourth of the next; with a section for the room alone, down from the
/// second card of the row above still went to the last card.
///
/// It stands in the line of the row's title, clear of the cards' own
/// line, so moving right from the last card does not reach it.
private struct RowEndFocus: View {
    /// False while a favorite is being moved (see `FavoriteMove`).
    let takesFocus: Bool
    let onFocus: () -> Void

    @FocusState private var isFocused: Bool

    var body: some View {
        Color.clear
            .focusable(takesFocus)
            .focused($isFocused)
            .onChange(of: isFocused) { _, focused in
                if focused { onFocus() }
            }
            // Not a stop for VoiceOver: the last card is.
            .accessibilityHidden(true)
    }
}

/// A card on its way out of a row, and its place there.
private struct LeavingCard {
    let station: Station
    let index: Int
}

/// A card a move just carried. Every one is distinct, so carrying the
/// same card again scrolls after it again.
private struct CarriedCard: Equatable {
    let stationId: Int
    private let token = UUID()

    init(stationId: Int) {
        self.stationId = stationId
    }
}

/// A request to move focus to one card of the home screen. A station can
/// stand in several rows, so the request names the row too. Every request
/// is distinct, even for the same card, so asking again moves focus again.
struct CardFocusRequest: Equatable {
    let shelf: StationShelf.ID
    let stationId: Int
    private let token = UUID()

    init(shelf: StationShelf.ID, stationId: Int) {
        self.shelf = shelf
        self.stationId = stationId
    }
}

/// Gives a card focus when a request names it, and reports when it takes
/// focus.
///
/// tvOS normally gives focus back to the card that was focused when a
/// full-screen cover closes; this makes sure of it (and covers the card
/// that took the place of one that left the row). Each card tracks only
/// its own focus, so moving focus redraws two cards, not the whole row.
private struct FocusOnRequest: ViewModifier {
    let stationId: Int
    /// A request for the card's row, or nil.
    let request: CardFocusRequest?
    let onFocus: () -> Void

    @FocusState private var isFocused: Bool

    func body(content: Content) -> some View {
        content
            .focused($isFocused)
            .onChange(of: request) { _, request in
                if request?.stationId == stationId {
                    isFocused = true
                }
            }
            .onChange(of: isFocused) { _, focused in
                if focused { onFocus() }
            }
    }
}
