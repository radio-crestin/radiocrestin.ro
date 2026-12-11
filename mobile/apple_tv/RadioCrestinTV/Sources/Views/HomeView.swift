import SwiftUI

/// Sizes of the home screen, in points on tvOS's 1920 × 1080 canvas.
enum HomeLayout {
    static let screenWidth: CGFloat = 1920

    /// The screen's side margin: tvOS's safe area. The screen itself
    /// ignores the safe area, so the rows scroll to the screen's edges.
    static let margin: CGFloat = 80

    // The station page: the station that plays, full screen.
    /// The station page's height: the screen.
    static let heroHeight: CGFloat = 1080
    /// From the top of the screen to the brand mark's line.
    static let topBarTop: CGFloat = 70
    /// From the top of the screen to the station page's artwork: in the
    /// middle of the room between the corner's buttons and the screen's
    /// lower edge.
    static let heroContentTop: CGFloat = {
        let top = topBarTop + cornerButtonSide
        return ((top + heroHeight) / 2 - heroArtworkSide / 2).rounded()
    }()
    /// As large as on the player it replaced.
    static let heroArtworkSide: CGFloat = 440
    static let heroGap: CGFloat = 72
    /// The artwork, the lines and the buttons stand as one group in the
    /// middle of the screen's width.
    static let heroLeading: CGFloat =
        ((screenWidth - heroArtworkSide - heroGap - heroLinesWidth) / 2).rounded()
    /// From the screen's left edge to the hero's lines and buttons.
    static let heroTextLeading: CGFloat = heroLeading + heroArtworkSide + heroGap
    /// The player's lines: a long title slides within them.
    static let heroLinesWidth: CGFloat = 820
    // The lines and the buttons, one group in the middle of the artwork's
    // height, the gap between them the golden part of the room above and
    // under it (the user: "there is some space between metadata and the
    // controls.. remove that space and align things properly"; every
    // station kept a playlist item's scrubber room there, empty for a
    // radio). The lines stand in the same place for every station (the
    // user: "when i press next, there is no layout shift"); a playlist
    // station's scrubber comes between them and its buttons.
    static let goldenRatio: CGFloat = 1.618
    /// The scrubber's height (`VodProgressBar`): its dot's box, then the
    /// times under it.
    static let scrubberHeight: CGFloat = 36 + 4 + 22
    private static var groupRoom: CGFloat {
        heroArtworkSide - HomeHero.linesHeight - heroPlaySide
    }
    /// From the artwork's top to the station's line, as from the buttons to
    /// its lower edge.
    static let heroLinesInset: CGFloat = (groupRoom / (2 + 1 / goldenRatio)).rounded()
    /// Between the lines and the buttons, and around a scrubber.
    static let groupGap: CGFloat = (heroLinesInset / goldenRatio).rounded()
    /// From the top of the screen to a playlist item's scrubber.
    static let scrubberTop: CGFloat =
        heroContentTop + heroLinesInset + HomeHero.linesHeight + groupGap
    /// From the top of the screen to the hero's buttons: a playlist
    /// station's under its scrubber's room.
    static func heroControlsTop(scrubberRoom: Bool) -> CGFloat {
        scrubberRoom ? scrubberTop + scrubberHeight + groupGap : scrubberTop
    }
    /// From the top of the screen to the line over the title: a
    /// playlist's, which opens its items (`HomeChrome`).
    static let heroSubtitleTop: CGFloat =
        heroContentTop + heroLinesInset + HomeHero.statusHeight + HomeHero.subtitleGap

    /// The play button, larger than the buttons beside it. A little
    /// smaller than Now Playing's, in the measure of the station page's
    /// lines (the user: "make the main buttons a bit smaller").
    static let heroPlaySide: CGFloat = 88
    static let heroButtonSide: CGFloat = 68
    /// The song's like and dislike, after playback.
    static let heroSmallSide: CGFloat = 56
    static let heroGroupGap: CGFloat = 40
    /// The buttons in the top right corner.
    static let cornerButtonSide: CGFloat = 64

    // The rows.
    /// A station's artwork: six and a half fit, Apple TV's grid for square
    /// artwork, so the cut one tells the row goes on.
    static let tileSide: CGFloat = 230
    static let tileSpacing: CGFloat = 48
    /// How much the system enlarges the focused artwork
    /// (`.hoverEffect(.highlight)`): 208 pt came to 246 pt on the tvOS 27
    /// simulator.
    static let systemTileLift: CGFloat = 1.18
    /// How much more the focused artwork grows, under the system's lift
    /// (`FocusGrowth`): from across the room the system's alone was hard
    /// to tell from its neighbours.
    static let tileFocusGrowth: CGFloat = 1.08
    /// How much the focused artwork is enlarged in all: 208 pt to 265 pt.
    static let tileLift: CGFloat = systemTileLift * tileFocusGrowth
    /// How far the lift pushes the artwork's lower edge down.
    static let tileLiftOverhang: CGFloat = tileSide * (tileLift - 1) / 2
    /// The width a card's picture is asked of the CDN at. The hero asks
    /// for the same one.
    static let tilePictureWidth: CGFloat = tileSide * tileLift
    /// A row's title, one line.
    static let titleHeight: CGFloat = 37
    /// Between a row's title and its stations: the focused artwork's
    /// lift takes 28 pt of it.
    static let titleGap: CGFloat = 35
    static let rowTopInset: CGFloat = 20
    /// Under a row's cards: the focused card's caption moves down into
    /// it with the lifted artwork (28 pt).
    static let rowBottomInset: CGFloat = 60

    /// From the top of the screen to the first row: under the brand and
    /// the corner's buttons, with the room a selected button's name takes.
    static let listTop: CGFloat = 196

    /// What plays, over the first row (`NowPlayingRow`): its picture, and
    /// the room around it inside its focus platter.
    static let nowPlayingSide: CGFloat = 120
    static let nowPlayingInset: CGFloat = 16
    /// The room it takes over the rows, the gap under it included.
    static let nowPlayingRoom: CGFloat = nowPlayingSide + 2 * nowPlayingInset + 36

    /// From the top of the screen to the first row: under what plays,
    /// when something does.
    static func listTop(showsNowPlaying: Bool) -> CGFloat {
        listTop + (showsNowPlaying ? nowPlayingRoom : 0)
    }

    /// From the top of the page to the first row's cards: where every row
    /// in focus stands (see `scrollerHeight`).
    static var cardsTop: CGFloat { cardsTop(showsNowPlaying: false) }

    static func cardsTop(showsNowPlaying: Bool) -> CGFloat {
        listTop(showsNowPlaying: showsNowPlaying) + rowTopInset + titleHeight + titleGap
    }

    /// The height of the page's scroller, which is not the screen.
    ///
    /// tvOS scrolls the least that brings the focused card into the
    /// middle two thirds of its scroller. Measured on a scroller as tall
    /// as the screen: going down, the card stopped 180 pt over the lower
    /// edge, going up 180 pt under the upper one, a sixth of 1080 pt. So
    /// the first row, reached from below, stood high on the screen with
    /// the hero cut over it.
    ///
    /// One and a half times a card, the scroller's middle two thirds are
    /// exactly a card: every row in focus stands at one height, the one
    /// the first row has with the page at its top (see `scrollerTop`).
    /// The page shows past the scroller's edges, over the whole screen.
    static var scrollerHeight: CGFloat {
        cardHeight * 3 / 2
    }

    /// The sixth of the scroller tvOS keeps clear of the focused card,
    /// over it and under it.
    static var scrollerEdge: CGFloat {
        scrollerHeight / 6
    }

    /// From the top of the screen to the scroller: its middle two thirds
    /// lie on the first row's cards when the page stands at its top.
    static var scrollerTop: CGFloat { scrollerTop(showsNowPlaying: false) }

    static func scrollerTop(showsNowPlaying: Bool) -> CGFloat {
        cardsTop(showsNowPlaying: showsNowPlaying) - scrollerEdge
    }

    /// Under the last row: what lets the page scroll until that row
    /// stands where the others do, and no further.
    static var pageBottomInset: CGFloat {
        // And some more, so the last line shows whole.
        scrollerEdge - rowBottomInset + 80
    }

    /// How many whole cards stand side by side on the screen: a line
    /// of the grid at the end of the page.
    static var cardsPerLine: Int {
        let room = screenWidth - 2 * margin + tileSpacing
        return Int(room / (tileSide + tileSpacing))
    }

    /// The room a row of `count` cards leaves after its last card, from
    /// where the next card would stand to the screen's right edge. Zero
    /// for a row that goes on past the edge.
    static func roomAfter(cards count: Int) -> CGFloat {
        let nextCard = margin + CGFloat(count) * (tileSide + tileSpacing)
        return max(screenWidth - nextCard, 0)
    }

    private static var cardHeight: CGFloat {
        StationCard.height(width: tileSide)
    }
}

/// What the home screen asks the app to do.
enum HomeCommand {
    /// A station's card was pressed (see `StationPress`), in the row as
    /// it is shown: previous / next walk that order from then on.
    case press(Station, in: StationShelf)
    /// The hero's play / pause button, for the station it shows.
    case playPause(Station)
    /// The hero's previous / next button: the station `by` places from
    /// the one it shows plays.
    case skip(from: Station, by: Int)
    /// Opens the full-screen player: a video or TV station.
    case openPlayer(Station)
    /// The resting screen at once: the corner's screensaver button, or
    /// Back while a station plays (see `HomeBack`).
    case restNow
}

/// The home screen: the list of all the stations, in rows that scroll
/// sideways (the favorites, "Pentru tine", then one row per category; the
/// stations without one close the page in a grid, see
/// `HomeShelves.lines`), and over it, once a station is picked, the
/// station page: the station that plays, large, with its buttons
/// (`PlayingStationHero`, `HomeChrome`), and no rows.
///
/// Back on the station page goes back to the list, the focus on the card
/// the station was picked from, the list scrolled as it was: the list
/// stays under the page, out of the focus's reach, instead of being
/// built again. The user asked for it ("when selecting one then open the
/// station page without the bottom list, then when pressing back go again
/// to the list and use the same focus as before"). It replaced one screen
/// where the rows rested under the player.
///
/// The system does the scrolling: the scroller is sized so that where
/// tvOS puts the focused card is the place it should stand in (see
/// `HomeLayout.scrollerHeight`). That leaves the top of the page over the
/// scroller's upper edge, where tvOS gives focus to nothing: the list's
/// buttons (`HomeListHeader`) are drawn over the page instead.
struct HomeView: View {
    @ObservedObject var appState: AppState

    /// Moves focus to one card, e.g. the card Now Playing was opened from
    /// once it closes.
    let focusRequest: CardFocusRequest?
    /// Changed when the screensaver ends: the card or the button that held
    /// the focus before takes it back, the page scrolled as it was.
    var refocus: UUID? = nil
    /// Changed when a card tuned a station in, or Back woke the playing
    /// screen: the station page opens, its play button in focus.
    var playFocus: UUID? = nil

    /// The current station's audio, for a playlist's items.
    let player: AudioPlayer
    let songRatings: SongRatings
    let nightModes: NightModes
    /// "Versuri pe ecranul de redare", for the lyrics button.
    let ambient: AmbientSettings
    /// The landscape pictures behind the screen.
    let gallery: BackgroundGallery

    /// A card was pressed, or one of the station page's buttons.
    let onCommand: (HomeCommand) -> Void
    let onOpenSettings: () -> Void

    /// Kept, not observed: as state of this screen, every move of the
    /// focus redrew all the rows.
    @State private var focus = HomeFocus()

    /// Kept, not observed, for the same reason: it changes when focus
    /// crosses the first row's lower edge.
    @State private var top = HomeTop()

    /// The latest request to move focus: `focusRequest`, or the screen's
    /// own (the first card under a row that emptied under the focus, the
    /// card focus comes back to from the station page).
    @State private var cardFocus: CardFocusRequest?

    /// The favorite being moved along its row, if any (`FavoriteMove`).
    /// Meanwhile nothing else on the screen takes focus.
    @State private var favoriteMove: FavoriteMove?

    @Namespace private var focusScope
    /// The station page shows, over the list.
    @State private var showsStationPage = false
    /// What plays, over the rows, opened it: Back gives it the focus
    /// back, not a card.
    @State private var openedFromHeader = false
    /// Play takes the focus: the station page opened.
    @State private var chromePlayFocus: UUID?
    /// One of the page's controls holds the focus: until then the card that
    /// opened it keeps it (see `openStationPage`).
    @State private var pageHoldsFocus = false
    /// What plays, over the rows, holds the focus.
    @FocusState private var nowPlayingFocused: Bool
    /// What last held the focus over the rows: it takes it back.
    @State private var topHeldNowPlaying = true
    /// The list's buttons take the focus: Up from the first row, or the
    /// screensaver ended over them.
    @State private var headerFocus: UUID?

    var body: some View {
        let shelves = appState.homeShelves
        let first = shelves.first { !$0.stations.isEmpty }
        ZStack(alignment: .top) {
            // Not drawn again under the page (see `UpdatedWhileShown`).
            UpdatedWhileShown(isShown: !showsStationPage) {
                list(shelves, first: first)
            }
            .equatable()
            .opacity(showsStationPage ? 0 : 1)
            // Out of the focus's reach under the page; it keeps its
            // scroll and its cards' focus memory.
            .disabled(showsStationPage && pageHoldsFocus)
            stationPage(shelves)
                .opacity(showsStationPage ? 1 : 0)
                .allowsHitTesting(showsStationPage)
        }
        .animation(.easeInOut(duration: Self.pageFade), value: showsStationPage)
        .background {
            ZStack {
                HomeBackdrop()
                PictureBackdrop(gallery: gallery)
                // As dark as the picture's dim (0.62) leaves a bright
                // landscape: the fire itself is dark.
                FireplaceBackdrop(dim: 0.45)
                VideoBackdrop(player: player)
                    .opacity(showsStationPage ? 1 : 0)
                PlayerShade()
            }
        }
        .ignoresSafeArea()
        .focusScope(focusScope)
        .modifier(BackCommand(
            top: top,
            isStationPage: showsStationPage,
            toList: closeStationPage,
            toTop: { backToTop(first) }
        ))
        .onChange(of: playFocus) { _, _ in openStationPage() }
        .onChange(of: first?.id, initial: true) { _, id in
            top.firstRow(is: id)
        }
        .onChange(of: focusRequest) { _, request in
            cardFocus = request
        }
        .onChange(of: refocus) { _, _ in
            guard !showsStationPage else { return }
            if focus.isOnCard {
                focusLastCard()
            } else {
                focusListTop(preferringNowPlaying: topHeldNowPlaying)
            }
        }
    }

    /// The station page's fade, in and out.
    private static let pageFade: Double = 0.35

    // MARK: - The station page

    private func stationPage(_ shelves: [StationShelf]) -> some View {
        ZStack(alignment: .top) {
            PlayingStationHero(appState: appState, player: player, shelves: shelves)
                .frame(height: HomeLayout.heroHeight, alignment: .top)
            HomeChrome(
                appState: appState,
                focus: focus,
                shelves: shelves,
                isActive: showsStationPage,
                isLocked: favoriteMove != nil,
                player: player,
                songRatings: songRatings,
                nightModes: nightModes,
                ambient: ambient,
                onOpenSettings: onOpenSettings,
                onCommand: onCommand,
                onBack: closeStationPage,
                refocus: showsStationPage ? refocus : nil,
                playFocus: chromePlayFocus,
                onTookFocus: { pageHoldsFocus = true },
                focusScope: focusScope
            )
        }
    }

    /// The station page opens over the list, play in focus. The card that
    /// held the focus is remembered (`HomeFocus.lastCard`).
    ///
    /// The list stays within the focus's reach until play takes it, so the
    /// focus goes from the card straight to play: taken from the card at
    /// once, it was nowhere for a moment, and an Apple TV 4K busy tuning in
    /// gave it to "Postul anterior", the line's first button, before play
    /// took it (the user: "i don't want to see the focus change after
    /// rendering").
    private func openStationPage() {
        guard appState.homeHero(in: appState.homeShelves) != nil else { return }
        if !showsStationPage {
            openedFromHeader = !focus.isOnCard
            pageHoldsFocus = false
        }
        showsStationPage = true
        chromePlayFocus = UUID()
        Task { @MainActor in
            // Out of reach all the same, should play never take it.
            try? await Task.sleep(for: .seconds(3))
            if showsStationPage { pageHoldsFocus = true }
        }
    }

    /// Back on the station page: the list, the focus back on the card it
    /// had, or the first row's first.
    private func closeStationPage() {
        showsStationPage = false
        PlayerFocus.shared.set(false)
        Task { @MainActor in
            // Focusable first: the list is enabled again.
            try? await Task.sleep(for: .milliseconds(60))
            if openedFromHeader {
                focusListTop()
                return
            }
            let shelves = appState.homeShelves
            let shelf = focus.lastShelf.flatMap { id in shelves.first { $0.id == id } }
            focusCard(in: shelf ?? shelves.first { !$0.stations.isEmpty })
        }
    }

    // MARK: - The list

    private func list(_ shelves: [StationShelf], first: StationShelf?) -> some View {
        let playing = appState.homeHero(in: shelves)?.station
        let isActive = !showsStationPage && favoriteMove == nil
        return ZStack(alignment: .top) {
            page(shelves, firstShelf: first?.id, showsNowPlaying: playing != nil)
            if let playing {
                nowPlaying(playing, isActive: isActive)
            }
            HomeListHeader(
                top: top,
                isActive: isActive,
                focusRequest: headerFocus,
                onOpenSettings: onOpenSettings,
                onFocus: {
                    topHeldNowPlaying = false
                    listTopTookFocus()
                },
                onDown: { if playing != nil { nowPlayingFocused = true } }
            )
            HomeTopFade(top: top)
        }
        // What plays comes and goes with a fade; one station after
        // another is a cut (`StationChange`).
        .animation(.easeInOut(duration: 0.35), value: playing != nil)
    }

    /// What plays, over the rows (`NowPlayingOverlay`).
    private func nowPlaying(_ station: Station, isActive: Bool) -> some View {
        NowPlayingOverlay(
            top: top,
            station: station,
            player: player,
            isActive: isActive,
            isFocused: $nowPlayingFocused,
            action: { pressNowPlaying(station) },
            onUp: { headerFocus = UUID() },
            onDown: { focusCard(in: appState.homeShelves.first { !$0.stations.isEmpty }) }
        )
        .onChange(of: nowPlayingFocused) { _, focused in
            guard focused else { return }
            topHeldNowPlaying = true
            listTopTookFocus()
        }
    }

    /// A press on what plays: its page, the station playing. Shown but
    /// not playing (paused, or the one heard last before the app opened),
    /// it plays as a press on its card does, in that card's row (the user:
    /// "when i get back and i press on it, it's not starting that exact
    /// station").
    private func pressNowPlaying(_ station: Station) {
        let plays = appState.currentStation?.id == station.id && player.wantsToPlay
        guard !plays, let shelf = appState.linkedStation(slug: station.slug)?.shelf
            ?? appState.homeShelves.first(where: { $0.stations.contains { $0.id == station.id } })
        else {
            openStationPage()
            return
        }
        onCommand(.press(station, in: shelf))
    }

    private func listTopTookFocus() {
        focus.controlsTookFocus()
        top.controlsTookFocus()
        PlayerFocus.shared.set(false)
    }

    /// Up from the first row, Back from the page opened over the rows:
    /// what plays, or the list's buttons when nothing does.
    private func focusListTop(preferringNowPlaying: Bool = true) {
        if preferringNowPlaying, appState.homeHero(in: appState.homeShelves) != nil {
            nowPlayingFocused = true
        } else {
            headerFocus = UUID()
        }
    }

    private func page(
        _ shelves: [StationShelf],
        firstShelf: StationShelf.ID?,
        showsNowPlaying: Bool
    ) -> some View {
        ScrollView(.vertical) {
            // Not lazy, so every row has its height from the start and a
            // row coming in above the focused one (the first favorite)
            // moves it by exactly that. Each row still builds only the
            // cards on screen.
            VStack(alignment: .leading, spacing: 0) {
                // The brand's and the list's buttons' room, and what plays.
                // Where it stands tells how far the page scrolled: what
                // plays, drawn over the page, goes up with it (`HomeTop`).
                Color.clear.frame(height: HomeLayout.listTop(showsNowPlaying: showsNowPlaying))
                    .onGeometryChange(for: CGFloat.self) { $0.frame(in: .scrollView).minY } action: { minY in
                        top.pageMoved(by: -minY - HomeLayout.scrollerTop(showsNowPlaying: showsNowPlaying))
                    }
                let lines = HomeShelves.lines(of: shelves, perLine: HomeLayout.cardsPerLine)
                ForEach(lines) { line in
                    let shelf = line.shelf
                    StationShelfRow(
                        shelf: line.shown,
                        showsTitle: line.isFirst,
                        appState: appState,
                        move: $favoriteMove,
                        focusRequest: cardFocus,
                        focusScope: focusScope,
                        holdsDefaultFocus: shelf.id == firstShelf && line.isFirst
                            && !showsNowPlaying,
                        // The row whole, not the line: previous / next
                        // walk every station of a grid.
                        onSelect: { onCommand(.press($0, in: shelf)) },
                        onFocus: {
                            focus.cardTookFocus(stationId: $0.id, in: shelf.id)
                            top.cardTookFocus(in: shelf.id)
                        },
                        onEmptied: { focusFirstCard(under: shelf, in: shelves) },
                        // Up from the first row with stations (Favorite
                        // can be empty): the list's buttons.
                        onUp: shelf.id == firstShelf && line.isFirst
                            ? { focusListTop() } : nil
                    )
                }
                if appState.homeDisplay.showsNoFavorites(in: shelves) {
                    NoFavoritesNote()
                }
            }
            // The page starts at the screen's top, above the scroller.
            .padding(.top, -HomeLayout.scrollerTop(showsNowPlaying: showsNowPlaying))
            .padding(.bottom, HomeLayout.pageBottomInset)
        }
        .frame(height: HomeLayout.scrollerHeight)
        // The page shows over the whole screen (see
        // `HomeLayout.scrollerHeight`).
        .scrollClipDisabled()
        .padding(.top, HomeLayout.scrollerTop(showsNowPlaying: showsNowPlaying))
        .frame(maxHeight: .infinity, alignment: .top)
    }

    // MARK: - Moving focus

    /// Gives focus to the first card of the first row with stations under
    /// `shelf`, or else over it.
    private func focusFirstCard(
        under shelf: StationShelf,
        in shelves: [StationShelf]
    ) {
        let others = shelves.filter {
            $0.id != shelf.id && !$0.stations.isEmpty
        }
        let index = shelves.firstIndex { $0.id == shelf.id } ?? 0
        let below = shelves[index...].first { other in
            others.contains { $0.id == other.id }
        }
        guard let target = below ?? others.last,
              let station = target.stations.first
        else { return }
        cardFocus = CardFocusRequest(shelf: target.id, stationId: station.id)
    }

    /// Back to the card that held focus last, while the screensaver's own
    /// focus target still covers the screen (see `IdleOverlay`): the focus
    /// goes straight there, and the page stays where it was.
    private func focusLastCard() {
        guard let shelf = focus.lastShelf else { return }
        focusCard(in: appState.homeShelves.first { $0.id == shelf })
    }

    /// Gives focus to a card of `shelf`: the one that held it last there,
    /// which is still on screen in a row that scrolled sideways, or else
    /// the row's first.
    private func focusCard(in shelf: StationShelf?) {
        guard let shelf else { return }
        let last = focus.lastCard[shelf.id]
        let held = shelf.stations.contains { $0.id == last }
        guard let stationId = held ? last : shelf.stations.first?.id
        else { return }
        cardFocus = CardFocusRequest(shelf: shelf.id, stationId: stationId)
    }

    /// Menu, from a row under the first one: back to the top of the
    /// list, as in Apple's apps. A second Menu leaves the app.
    private func backToTop(_ first: StationShelf?) {
        focusCard(in: first)
        Task {
            // Should focus not get there (the card is not on screen),
            // Menu leaves the app the next time instead of doing nothing
            // for good.
            try? await Task.sleep(for: .milliseconds(600))
            top.gaveUpGoingBack()
        }
    }
}

/// What Back does on the home screen (see `HomeBack`).
///
/// A modifier of its own: it alone follows `HomeTop`, so crossing the
/// first row's edge does not redraw the rows.
private struct BackCommand: ViewModifier {
    @ObservedObject var top: HomeTop
    let isStationPage: Bool
    let toList: () -> Void
    let toTop: () -> Void

    func body(content: Content) -> some View {
        content.onExitCommand(perform: handler)
    }

    /// Nil leaves Back to the system, which leaves the app.
    private var handler: (() -> Void)? {
        switch HomeBack.action(isStationPage: isStationPage, isPastFirstRow: top.isPastFirstRow) {
        case .toList: toList
        case .toTop: toTop
        case .leave: nil
        }
    }
}

/// What Back does on the home screen: from the station page, the list;
/// on the list, as in Apple's apps, from a row under the first one back
/// to the top, and at the top out of the app. On the playing screen
/// (the screensaver) Back wakes the station page (`RootView`).
enum HomeBack: Equatable {
    case toList
    case toTop
    /// The system's: out of the app.
    case leave

    static func action(isStationPage: Bool, isPastFirstRow: Bool) -> HomeBack {
        if isStationPage { return .toList }
        return isPastFirstRow ? .toTop : .leave
    }
}

/// Under the screen's upper edge once the page has scrolled: the row
/// that leaves the screen there fades out instead of being cut through
/// its captions.
private struct HomeTopFade: View {
    @ObservedObject var top: HomeTop

    var body: some View {
        // The page's own backdrop, drawn again over the rows and let
        // through less and less from the screen's edge down: its colour
        // there, whatever that is.
        HomeBackdrop()
            .mask(alignment: .top) {
                LinearGradient(
                    colors: [.black, .clear],
                    startPoint: .top, endPoint: .bottom
                )
                .frame(height: 96)
            }
        .opacity(top.isPastFirstRow ? 1 : 0)
        .animation(HomeTop.change, value: top.isPastFirstRow)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// What plays, over the rows: drawn over the page like the list's
/// buttons, as tvOS gives focus to nothing over the scroller's upper
/// edge. It fades out with the page's top, out of the focus's reach.
private struct NowPlayingOverlay: View {
    @ObservedObject var top: HomeTop
    let station: Station
    let player: AudioPlayer
    let isActive: Bool
    var isFocused: FocusState<Bool>.Binding
    let action: () -> Void
    /// Up: the corner's buttons, which tvOS does not find on its own
    /// (they stand far to the right, over the page).
    let onUp: () -> Void
    /// Down: the first row's card that held the focus last, or its first,
    /// not the one tvOS finds under the wide button.
    let onDown: () -> Void

    /// Clear at the page's top, gone once it has risen to the brand's line.
    static func opacity(scrolled: CGFloat) -> Double {
        let rise = HomeLayout.listTop - HomeLayout.topBarTop
        return Double(min(1, max(0, (rise - scrolled) / rise)))
    }

    var body: some View {
        let takesFocus = isActive && !top.isPastFirstRow
        NowPlayingRow(station: station, player: player, action: action)
            .disabled(!takesFocus)
            .focused(isFocused)
            .onMoveCommand { direction in
                switch direction {
                case .up: onUp()
                case .down: onDown()
                default: break
                }
            }
            // Its edge on the rows' first cards.
            .padding(.leading, HomeLayout.margin)
            .padding(.top, HomeLayout.listTop)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            // Part of the list (the user: "make sure that the current
            // playing on homescreen is part of the list and it's scrolled
            // up when i go and focus on items"): it goes up with the page,
            // fading out as it reaches the brand's line.
            .offset(y: -top.scrolled)
            .opacity(Self.opacity(scrolled: top.scrolled))
            .accessibilityHidden(!takesFocus)
            .transition(.opacity)
    }
}

/// Where the home screen's focus is, or was last among the cards.
@MainActor
final class HomeFocus: ObservableObject {
    /// Whether a card has taken focus yet.
    @Published private(set) var hasReachedCard = false

    /// The card that held focus last in each row: where focus goes back
    /// to in that row.
    private(set) var lastCard: [StationShelf.ID: Int] = [:]
    /// The row of the card that held focus last.
    private(set) var lastShelf: StationShelf.ID?

    /// False while a button (the list's or the station page's) holds the
    /// focus. Published on the change only.
    @Published private(set) var isOnCard = true

    func cardTookFocus(stationId: Int, in shelf: StationShelf.ID) {
        if !isOnCard { isOnCard = true }
        PlayerFocus.shared.set(false)
        lastCard[shelf] = stationId
        lastShelf = shelf
        // Published once: a move from card to card redraws nothing.
        if !hasReachedCard {
            hasReachedCard = true
        }
    }

    func controlsTookFocus() {
        if isOnCard { isOnCard = false }
    }
}

/// Whether the page stands at its top.
@MainActor
final class HomeTop: ObservableObject {
    /// True while a row under the first one holds focus: the page has
    /// scrolled, and its top (the hero, its buttons, Settings) is out of
    /// sight.
    @Published private(set) var isPastFirstRow = false

    /// The row holding focus. Nil while Settings or one of the hero's
    /// buttons does.
    private var focusedShelf: StationShelf.ID?
    private var firstShelf: StationShelf.ID?

    /// How the top's own controls come and go.
    static let change: Animation = .easeInOut(duration: 0.2)

    /// How far the page has scrolled from its top, for what plays, which
    /// goes up with it as if it were the list's first item. Published by
    /// the half point: a scroll sends it at every frame.
    @Published private(set) var scrolled: CGFloat = 0

    func pageMoved(by offset: CGFloat) {
        let offset = max(0, offset)
        if abs(offset - scrolled) >= 0.5 { scrolled = offset }
    }

    func cardTookFocus(in shelf: StationShelf.ID) {
        focusedShelf = shelf
        update()
    }

    func controlsTookFocus() {
        focusedShelf = nil
        update()
    }

    /// The first row with stations. It changes under the focus when the
    /// first favorite is added or the last one removed.
    func firstRow(is shelf: StationShelf.ID?) {
        firstShelf = shelf
        update()
    }

    /// Menu asked for the top and focus did not get there.
    func gaveUpGoingBack() {
        if isPastFirstRow {
            isPastFirstRow = false
        }
    }

    private func update() {
        let past = focusedShelf != nil && focusedShelf != firstShelf
        if past != isPastFirstRow {
            isPastFirstRow = past
        }
    }
}

/// The hero for the station that plays (see `HomeHeroStation`). A view
/// of its own, so that a new song or listener count redraws the hero and
/// not the rows.
private struct PlayingStationHero: View {
    @ObservedObject var appState: AppState
    @ObservedObject var player: AudioPlayer
    let shelves: [StationShelf]

    /// The station has been connecting for long enough to say so (see
    /// `connectingGrace`).
    @State private var saysConnecting = false

    var body: some View {
        let hero = appState.homeHero(in: shelves)
        let connecting = Connecting(
            stationId: hero?.station.id,
            isOn: hero?.reason == .current && appState.isPlaybackConnecting
        )
        Group {
            if let hero {
                let station = hero.station
                let isCurrent = hero.reason == .current
                HomeHero(
                    station: station,
                    playback: .init(
                        isCurrent: isCurrent,
                        isPaused: appState.isPlaybackPaused
                    ),
                    isConnecting: connecting.isOn && saysConnecting,
                    wasHeardLast: hero.reason == .heardLast,
                    isFavorite: appState.isFavorite(station),
                    itemTitle: isCurrent ? player.currentPlaylistItem?.title : nil,
                    showsVideo: isCurrent && player.isVideoContent,
                    subtitleIsButton: station.kind == .playlist,
                    sign: PlaybackSign.shown(
                        isConnecting: connecting.isOn,
                        wantsToPlay: !isCurrent || !appState.isPlaybackPaused,
                        canPlay: !station.hasOnlyUnplayableItems
                    )
                )
            } else {
                Color.clear
            }
        }
        // Another station's lines and picture replace the last one's as a
        // cut, in the same places (see `HomeHero`): its logo from memory
        // (`StationLogos`), and for the stations before and after, its
        // song's picture too (`prefetchNeighbours`).
        .task(id: hero?.station.id) { await prefetchNeighbours(of: hero?.station) }
        .task(id: connecting) {
            saysConnecting = false
            guard connecting.isOn else { return }
            try? await Task.sleep(for: Self.connectingGrace)
            guard !Task.isCancelled else { return }
            saysConnecting = true
        }
    }

    /// A station that is connecting, to tell one station's wait from the
    /// next one's.
    private struct Connecting: Equatable {
        let stationId: Int?
        let isOn: Bool
    }

    /// How long a station connects before the hero says so. A station
    /// usually plays within a second: "SE CONECTEAZĂ" came and went at
    /// every change of station, a line flashing over the name. The hero
    /// says "SE AUDE ACUM" from the press, as the phone's play button
    /// shows the listener's intent at once, and names the wait only once
    /// there is one (the phone's grace, 3 s).
    private static let connectingGrace: Duration = .seconds(3)

    /// The app's content-change fade.
    @Environment(\.displayScale) private var displayScale

    /// The pictures of the two stations before and after, as this page
    /// asks for them: previous / next shows the new station's on the first
    /// frame, also at the second press of a quick run (the user: "optimize
    /// to have low latency, make sure that you display it very fast"; "the
    /// station thumbnail, very low latency").
    private func prefetchNeighbours(of station: Station?) async {
        guard let station else { return }
        let next = appState.nextStation(after: station)
        let previous = appState.previousStation(before: station)
        let neighbours = [
            next, previous,
            next.flatMap { appState.nextStation(after: $0) },
            previous.flatMap { appState.previousStation(before: $0) },
        ].compactMap { $0 }.filter { $0.id != station.id }
        let requests = neighbours.map {
            StationArtwork.urls(for: $0, width: HomeLayout.tilePictureWidth, scale: displayScale)
        }
        await withTaskGroup(of: Void.self) { group in
            for urls in requests {
                group.addTask { @MainActor in _ = await ArtworkLoader.shared.image(for: urls) }
            }
        }
    }
}

/// Content that SwiftUI leaves as it is while it does not show: the list
/// under the station page. It is drawn again, with what changed meanwhile,
/// as it shows again.
///
/// Every change of the app's state (the station, connecting, playing, a
/// metadata merge) built all the rows again under the page, about 15 ms a
/// time and six times per change of station: the frame that showed the
/// next station waited for it (measured on the tvOS 26.5 simulator, Release
/// build). The list stays in place, so it keeps its scroll and its cards'
/// focus memory.
private struct UpdatedWhileShown<Content: View>: View, Equatable {
    let isShown: Bool
    @ViewBuilder let content: () -> Content

    var body: some View { content() }

    static func == (lhs: Self, rhs: Self) -> Bool {
        !lhs.isShown && !rhs.isShown
    }
}

/// The video of the station that plays, a TV or a playlist's video, behind
/// the whole screen, darkened under the player's lines and the rows.
private struct VideoBackdrop: View {
    @ObservedObject var player: AudioPlayer

    var body: some View {
        ZStack {
            if player.isVideoContent {
                VideoSurfaceView(player: player.avPlayer)
                LinearGradient(
                    colors: [.black.opacity(0.8), .black.opacity(0.35), .black.opacity(0.9)],
                    startPoint: .top, endPoint: .bottom
                )
            }
        }
        .ignoresSafeArea()
        .animation(.easeInOut(duration: 0.6), value: player.isVideoContent)
        .accessibilityHidden(true)
    }
}

/// The landscape picture of the hour behind the whole screen, darkened so
/// the grey captions keep their contrast, as behind the player before.
private struct PictureBackdrop: View {
    @ObservedObject var gallery: BackgroundGallery

    var body: some View {
        if gallery.current != nil {
            BackgroundPicture(gallery: gallery, fallback: nil)
                .overlay(Color.black.opacity(0.62))
                .ignoresSafeArea()
                .accessibilityHidden(true)
        }
    }
}

/// Darker behind the player and the corner, whatever shows behind them:
/// a bright picture or video left the song and the buttons hard to read.
private struct PlayerShade: View {
    var body: some View {
        ZStack {
            RadialGradient(
                colors: [.black.opacity(0.45), .clear],
                center: UnitPoint(x: 0.5, y: 0.4),
                startRadius: 0, endRadius: 900
            )
            LinearGradient(
                colors: [.black.opacity(0.35), .clear],
                startPoint: .top, endPoint: UnitPoint(x: 0.5, y: 0.2)
            )
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// What the home screen says when Settings' "Categorii" shows only
/// "Favorite" and there is none yet: how to add one.
private struct NoFavoritesNote: View {
    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
            Text("Niciun post la Favorite")
                .font(.system(size: 34, weight: .bold))
                .foregroundStyle(Theme.textPrimary)
            Text("Pe pagina postului care cântă apasă „Adaugă la favorite”, sau alege „Toate” la Setări → Categorii, ține apăsat pe un post și adaugă-l la favorite.")
                .font(.system(size: 26))
                .foregroundStyle(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: 1100, alignment: .leading)
        .padding(.horizontal, HomeLayout.margin)
        .padding(.top, Theme.Spacing.lg)
        .accessibilityElement(children: .combine)
    }
}
