import SwiftUI

/// Sizes of the home screen, in points on tvOS's 1920 × 1080 canvas.
enum HomeLayout {
    static let screenWidth: CGFloat = 1920

    /// The screen's side margin: tvOS's safe area. The screen itself
    /// ignores the safe area, so the rows scroll to the screen's edges.
    static let margin: CGFloat = 80

    // The player on top. Tall enough that, at rest, only the first row
    // shows under it, low on the screen with room between them: the
    // second row's title starts below the screen.
    static let heroHeight: CGFloat = 868
    /// From the top of the screen to the brand mark's line.
    static let topBarTop: CGFloat = 70
    /// From the top of the screen to the player's artwork, which stands
    /// in the middle of the free room: the station that plays is the page.
    static let heroContentTop: CGFloat = {
        // In the middle of the room between the corner buttons and the
        // resting rows' title.
        let top = topBarTop + cornerButtonSide
        let bottom = heroHeight + rowTopInset
        return ((top + bottom) / 2 - heroArtworkSide / 2).rounded()
    }()
    /// As large as on the player it replaced.
    static let heroArtworkSide: CGFloat = 440
    static let heroGap: CGFloat = 72
    /// The artwork a little in from the screen's margin.
    static let heroLeading: CGFloat = margin + 72
    /// From the screen's left edge to the hero's lines and buttons.
    static let heroTextLeading: CGFloat = heroLeading + heroArtworkSide + heroGap
    /// The player's lines, up to the screen's right margin.
    static let heroLinesWidth: CGFloat = screenWidth - margin - heroTextLeading
    /// From the top of the screen to the hero's buttons.
    static let heroControlsTop: CGFloat =
        heroContentTop + heroLinesInset + HomeHero.linesHeight + heroLinesToControls

    // The lines and the buttons, one group in the middle of the artwork's
    // height: as much room over it as under it, and the golden ratio's
    // smaller part of that between the lines and the buttons.
    private static let goldenRatio: CGFloat = 1.618
    private static var heroGroupRoom: CGFloat {
        heroArtworkSide - HomeHero.linesHeight - heroPlaySide
    }
    /// From the artwork's top to the station's line.
    static let heroLinesInset: CGFloat =
        (heroGroupRoom / (2 + 1 / goldenRatio)).rounded()
    /// From the artist's line to the buttons.
    static let heroLinesToControls: CGFloat =
        (heroLinesInset / goldenRatio).rounded()
    // A playlist's item that plays has a scrubber between the lines and
    // the buttons: the same golden spacing, around one more piece, the
    // group still in the middle of the artwork's height.
    /// The scrubber's height (`VodProgressBar`): its dot's box, then the
    /// times under it.
    static let scrubberHeight: CGFloat = 36 + 4 + 22
    private static var scrubbingRoom: CGFloat {
        heroArtworkSide - HomeHero.linesHeight - scrubberHeight - heroPlaySide
    }
    private static let scrubbingLinesInset: CGFloat =
        (scrubbingRoom / (2 + 2 / goldenRatio)).rounded()
    private static let scrubbingGap: CGFloat =
        (scrubbingLinesInset / goldenRatio).rounded()
    /// From the top of the screen to a playlist item's scrubber.
    static let scrubberTop: CGFloat =
        heroContentTop + scrubbingLinesInset + HomeHero.linesHeight + scrubbingGap

    /// From the artwork's top to the station's line.
    static func heroLinesInset(hasScrubber: Bool) -> CGFloat {
        hasScrubber ? scrubbingLinesInset : heroLinesInset
    }

    /// From the top of the screen to the hero's buttons.
    static func heroControlsTop(hasScrubber: Bool) -> CGFloat {
        hasScrubber ? scrubberTop + scrubberHeight + scrubbingGap : heroControlsTop
    }

    /// From the top of the screen to the line under the title: a
    /// playlist's, which opens its items (`HomeChrome`).
    static func heroSubtitleTop(hasScrubber: Bool) -> CGFloat {
        heroContentTop + heroLinesInset(hasScrubber: hasScrubber)
            + HomeHero.statusHeight + HomeHero.titleGap + HomeHero.titleHeight + 6
    }

    /// The play button, larger than the buttons beside it.
    static let heroPlaySide: CGFloat = 100
    /// The same sizes as on Now Playing.
    static let heroButtonSide: CGFloat = 80
    /// The song's like and dislike, after playback.
    static let heroSmallSide: CGFloat = 64
    static let heroGroupGap: CGFloat = 40
    /// The buttons in the top right corner.
    static let cornerButtonSide: CGFloat = 64
    /// From the top of the screen to the strip that hands focus between
    /// the hero's buttons and the rows (see `HomeChrome`): under the
    /// buttons, in the line of their names.
    static let bridgeTop: CGFloat = heroControlsTop(hasScrubber: true) + heroPlaySide + 12
    static let bridgeHeight: CGFloat = 24

    // The rows.
    /// How far the page scrolls up when the focus comes down to the
    /// first row: at rest only the top half of its cards shows under the
    /// player; in focus the rows take the screen's lower four fifths.
    static let restingRowsDrop: CGFloat = 672
    /// Where a focused row's cards stand on the screen.
    static var focusedCardsTop: CGFloat { cardsTop - restingRowsDrop }
    /// The rows in focus, a little larger.
    static let focusedRowsScale: CGFloat = 1.04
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

    /// From the top of the page to the first row's cards.
    static var cardsTop: CGFloat {
        heroHeight + rowTopInset + titleHeight + titleGap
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
    static var scrollerTop: CGFloat {
        focusedCardsTop - scrollerEdge
    }

    /// Under the last row: what lets the page scroll until that row
    /// stands where the others do, and no further.
    static var pageBottomInset: CGFloat {
        // The rows rest lower than they stand in focus: the room they
        // leave, and some more, so the last line shows whole.
        scrollerEdge - rowBottomInset + restingRowsDrop + 80
    }

    /// The room a row of `count` cards leaves after its last card, from
    /// where the next card would stand to the screen's right edge. Zero
    /// for a row that goes on past the edge.
    /// How many whole cards stand side by side on the screen: a line
    /// of the grid at the end of the page.
    static var cardsPerLine: Int {
        let room = screenWidth - 2 * margin + tileSpacing
        return Int(room / (tileSide + tileSpacing))
    }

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
    /// The lyrics opened or closed: the screensaver waits while they show.
    case lyricsShown(Bool)
}

/// The home screen, one page that scrolls: at its top the station that
/// plays shown large (`HomeHero`, `HomeHeroStation`), and under it the
/// stations in rows that scroll sideways: the favorites, then one row
/// per category. The stations without a category close the page in a
/// grid (see `HomeShelves.lines`).
///
/// The hero goes up with the page. It stood still at first, with the
/// rows passing under it: that left room for one whole row, and read as
/// a block in the way. Past the first row the rows have the screen: the
/// one in focus, the one before it and the start of the next.
///
/// The system does the scrolling: the scroller is sized so that where
/// tvOS puts the focused card is the place it should stand in (see
/// `HomeLayout.scrollerHeight`). Scrolling there from code, on top of the
/// system's own scrolling, fought it: the row stopped 75 pt short
/// whenever a row came in above it.
///
/// That leaves the top of the page over the scroller's upper edge, where
/// tvOS gives focus to nothing: Settings was out of reach there. What
/// takes focus at the top (Settings, the hero's buttons) is drawn over
/// the page instead, by `HomeChrome`, while the page stands at its top.
struct HomeView: View {
    @ObservedObject var appState: AppState

    /// Moves focus to one card, e.g. the card Now Playing was opened from
    /// once it closes.
    let focusRequest: CardFocusRequest?
    /// Changed when the screensaver ends: the card or the button that held
    /// the focus before takes it back, the page scrolled as it was. Left
    /// to itself, the focus went to a card of the first row, wherever it
    /// was before.
    var refocus: UUID? = nil
    /// Changed when a card tuned a station in: the player's play button
    /// takes the focus, and the rows go back to their resting place.
    var playFocus: UUID? = nil

    /// The current station's audio, for a playlist's items on top.
    let player: AudioPlayer
    let songRatings: SongRatings
    let nightModes: NightModes
    /// The landscape pictures behind the screen, as behind the player.
    let gallery: BackgroundGallery

    /// A card was pressed, or one of the hero's buttons.
    let onCommand: (HomeCommand) -> Void
    let onOpenSettings: () -> Void

    /// Kept, not observed: as state of this screen, every move of the
    /// focus redrew all the rows.
    @State private var focus = HomeFocus()

    /// Kept, not observed, for the same reason: it changes when focus
    /// crosses the first row's lower edge.
    @State private var top = HomeTop()

    /// Kept, not observed: it changes at every frame of a scroll.
    @State private var scroll = HomeScroll()

    /// The latest request to move focus: `focusRequest`, or the screen's
    /// own (the first card under a row that emptied under the focus, the
    /// card focus comes back to from the hero's buttons).
    @State private var cardFocus: CardFocusRequest?

    /// The favorite being moved along its row, if any (`FavoriteMove`).
    /// Meanwhile nothing else on the screen takes focus.
    @State private var favoriteMove: FavoriteMove?

    @Namespace private var focusScope
    /// Play takes the focus: after a tune-in (`playFocus`), or Up from the
    /// first row (`StationShelfRow.onUp`).
    @State private var chromePlayFocus: UUID?
    /// A card tuned a station in (`settleOnPlayer`): the rows fade out
    /// while the player fades in whole behind them, and the page moves to
    /// where it rests only then, unseen.
    @State private var rowsStepAside = false

    var body: some View {
        let shelves = appState.homeShelves
        let first = shelves.first { !$0.stations.isEmpty }
        ScrollViewReader { reader in
        ZStack(alignment: .top) {
            // Fixed behind the page: the rows scroll up over it while it
            // fades into the background (`StaysBehindPage`).
            PlayingStationHero(appState: appState, player: player, shelves: shelves)
                .frame(height: HomeLayout.heroHeight, alignment: .top)
                .modifier(StaysBehindPage(scroll: scroll, focus: focus, showsWhole: rowsStepAside))
            page(shelves, firstShelf: first?.id, reader: reader)
            HomeChrome(
                appState: appState,
                focus: focus,
                top: top,
                shelves: shelves,
                isLocked: favoriteMove != nil,
                player: player,
                songRatings: songRatings,
                nightModes: nightModes,
                onOpenSettings: onOpenSettings,
                onCommand: onCommand,
                refocus: refocus,
                playFocus: chromePlayFocus,
                focusScope: focusScope,
                // Down from the player: the row resting under it.
                onLeave: { focusRestingRow(in: shelves, else: first) }
            )
            .modifier(StaysBehindPage(scroll: scroll, focus: focus, showsWhole: rowsStepAside))
            HomeTopFade(top: top)
        }
        .background {
            ZStack {
                HomeBackdrop()
                PictureBackdrop(gallery: gallery)
                VideoBackdrop(player: player)
                PlayerShade()
            }
        }
        .ignoresSafeArea()
        .onChange(of: playFocus) { _, request in
            settleOnPlayer(request, reader: reader)
        }
        .focusScope(focusScope)
        .modifier(BackCommand(
            top: top,
            player: player,
            toTop: { backToTop(first) },
            rest: { onCommand(.restNow) }
        ))
        .onChange(of: first?.id, initial: true) { _, id in
            top.firstRow(is: id)
        }
        .onChange(of: focusRequest) { _, request in
            cardFocus = request
        }
        .onChange(of: refocus) { _, _ in focusLastCard() }
        }
    }

    // MARK: - The page

    private func page(
        _ shelves: [StationShelf],
        firstShelf: StationShelf.ID?,
        reader: ScrollViewProxy
    ) -> some View {
        ScrollView(.vertical) {
            // Not lazy, so every row has its height from the start and a
            // row coming in above the focused one (the first favorite)
            // moves it by exactly that. Each row still builds only the
            // cards on screen.
            VStack(alignment: .leading, spacing: 0) {
                // The player's room: it stands behind the page, fixed.
                Color.clear.frame(height: HomeLayout.heroHeight)
                VStack(alignment: .leading, spacing: 0) {
                let lines = HomeShelves.lines(of: shelves, perLine: HomeLayout.cardsPerLine)
                let restIndex = focus.restingLine.flatMap { id in
                    lines.firstIndex { $0.id == id }
                } ?? 0
                ForEach(Array(lines.enumerated()), id: \.element.id) { index, line in
                    let shelf = line.shelf
                    StationShelfRow(
                        shelf: line.shown,
                        showsTitle: line.isFirst,
                        revealsTitleWith: index == restIndex ? scroll : nil,
                        appState: appState,
                        move: $favoriteMove,
                        focusRequest: cardFocus,
                        focusScope: focusScope,
                        holdsDefaultFocus: appState.homeHero(in: shelves) == nil
                            && shelf.id == firstShelf
                            && line.isFirst,
                        // The row whole, not the line: previous / next
                        // walk every station of a grid.
                        onSelect: {
                            focus.restingLine = index == 0 ? nil : line.id
                            onCommand(.press($0, in: shelf))
                        },
                        onFocus: {
                            focus.cardTookFocus(stationId: $0.id, in: shelf.id)
                            focus.lineTookFocus(isAboveRestingLine: index < restIndex)
                            top.cardTookFocus(in: shelf.id)
                        },
                        onEmptied: { focusFirstCard(under: shelf, in: shelves) },
                        onUp: index == 0 ? { chromePlayFocus = UUID() } : nil
                    )
                    .background(alignment: .top) { restMarker(for: line) }
                    .modifier(ReportsLineTop(line: line.id, scroll: scroll))
                    // The lines over the resting one stay out of sight
                    // under the player.
                    .modifier(HiddenWhileResting(focus: focus, isHidden: index < restIndex))
                }
                }
                .modifier(QuietUntilFocused(focus: focus))
                .opacity(rowsStepAside ? 0 : 1)
            }
            // Where the scroller's top stands with the page at its top:
            // scrolled to, the page is back at its top.
            .background(alignment: .top) {
                VStack(spacing: 0) {
                    Color.clear.frame(height: HomeLayout.scrollerTop)
                    Color.clear.frame(height: 1).id(Self.pageTopID)
                }
            }
            .coordinateSpace(.named(Self.pageSpace))
            // The page starts at the screen's top, above the scroller.
            .padding(.top, -HomeLayout.scrollerTop)
            .padding(.bottom, HomeLayout.pageBottomInset)
        }
        .frame(height: HomeLayout.scrollerHeight)
        // The page shows over the whole screen (see
        // `HomeLayout.scrollerHeight`).
        .scrollClipDisabled()
        .modifier(ReportsScroll(scroll: scroll))
        .modifier(BackToPageTop(focus: focus, scroll: scroll) {
            scrollToRest(reader)
        })
        .padding(.top, HomeLayout.scrollerTop)
        .frame(maxHeight: .infinity, alignment: .top)
    }

    static let pageTopID = "page-top"
    /// The page's own coordinates, where each line's top is measured
    /// (`HomeScroll.lineTops`).
    static let pageSpace = "home-page"

    /// The page where it rests with the player in focus: the line a
    /// station was played from under the player, or else the page's top.
    private func scrollToRest(_ reader: ScrollViewProxy) {
        scroll.restTop = scroll.restTop(for: focus.restingLine)
        if let line = focus.restingLine {
            reader.scrollTo(Self.restID(line), anchor: .top)
        } else {
            reader.scrollTo(Self.pageTopID, anchor: .top)
        }
    }

    /// A card tuned a station in: the player takes the focus, and the page
    /// goes back to where it rests, the line played from under the player.
    ///
    /// The page does not scroll there in sight. It scrolled at first,
    /// with the player fading in behind it, on timers of their own: on the
    /// Apple TV 4K (A10X) the rows came back while the page still went
    /// down, the player and the rows over each other. Now one step after
    /// the other: the rows fade out as the player fades in whole, the page
    /// moves under them unseen, and they fade in again where they rest.
    private func settleOnPlayer(_ request: UUID?, reader: ScrollViewProxy) {
        scroll.isSettling = true
        withAnimation(.easeInOut(duration: Self.crossFade)) {
            rowsStepAside = true
        }
        chromePlayFocus = request
        Task {
            try? await Task.sleep(for: .seconds(Self.crossFade))
            if await playHasTakenFocus() {
                var still = Transaction()
                still.disablesAnimations = true
                withTransaction(still) { scrollToRest(reader) }
                // The page in its place before the rows show again.
                try? await Task.sleep(for: .milliseconds(100))
            }
            scroll.isSettling = false
            withAnimation(.easeIn(duration: 0.4)) { rowsStepAside = false }
        }
    }

    /// How long the rows take to fade out, and the player to fade in.
    private static let crossFade: Double = 0.35

    /// Waits a little for play to hold the focus: it moves there from the
    /// chrome (`HomeChrome.focusPlayAfterTuneIn`), a moment after.
    private func playHasTakenFocus() async -> Bool {
        for _ in 0..<10 where focus.isOnCard {
            try? await Task.sleep(for: .milliseconds(50))
        }
        return !focus.isOnCard
    }

    static func restID(_ line: ShelfLine.ID) -> String {
        "rest-\(line.shelf)-\(line.index)"
    }

    /// Where the scroller's top stands with `line` resting under the
    /// player: as far over the line as the page's top is over the first.
    private func restMarker(for line: ShelfLine) -> some View {
        Color.clear
            .frame(height: 1)
            .id(Self.restID(line.id))
            .padding(.top, -(HomeLayout.heroHeight - HomeLayout.scrollerTop))
            .frame(height: 1, alignment: .top)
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
    /// goes straight there, and the page stays where it was. A button of
    /// the top takes it back by itself (`HomeChrome`).
    private func focusLastCard() {
        guard focus.isOnCard, let shelf = focus.lastShelf else { return }
        focusCard(in: appState.homeShelves.first { $0.id == shelf })
    }

    private func focusRestingRow(in shelves: [StationShelf], else first: StationShelf?) {
        guard let line = focus.restingLine,
              let shelf = shelves.first(where: { $0.id == line.shelf })
        else { return focusCard(in: first) }
        focusCard(in: shelf)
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
    /// page, where Settings and the hero are, as in Apple's apps. A
    /// second Menu leaves the app.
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

/// Tells `HomeScroll` where the page stands, at every frame of a scroll.
///
/// tvOS 18 and later. A `GeometryReader` in the page, the way before
/// `onScrollGeometryChange`, is not told of the scrolling the focus
/// does: it reported the page at its top and nothing after.
private struct ReportsScroll: ViewModifier {
    let scroll: HomeScroll

    func body(content: Content) -> some View {
        if #available(tvOS 18.0, *) {
            content.onScrollGeometryChange(for: CGFloat.self) { geometry in
                geometry.contentOffset.y
            } action: { _, offset in
                scroll.pageMoved(to: -offset)
            }
        } else {
            content
        }
    }
}

/// How far the page has scrolled, frame by frame.
@MainActor
final class HomeScroll: ObservableObject {
    /// Where the top of the page stands on the screen: 0 with the page at
    /// its top, less once it has scrolled up.
    @Published private(set) var pageTop: CGFloat = 0

    /// Whether the scrolling is reported (see `ReportsScroll`). Where it
    /// is not, what is drawn over the page fades out when the page
    /// scrolls, in its place.
    static var isReported: Bool {
        if #available(tvOS 18.0, *) { true } else { false }
    }

    /// Where the top of the page stands while the player holds the focus:
    /// 0, or higher with the row a station was played from resting under
    /// the player (`HomeFocus.restingLine`).
    @Published var restTop: CGFloat = 0

    /// Where each line's top stands in the page (`HomeView.pageSpace`),
    /// measured: where the page rests for that line follows from it.
    var lineTops: [ShelfLine.ID: CGFloat] = [:]

    /// A card's tune-in is moving the page itself (`settleOnPlayer`).
    var isSettling = false

    /// Where the top of the page stands with `line` resting under the
    /// player, as the first line rests with the page at its top.
    func restTop(for line: ShelfLine.ID?) -> CGFloat {
        guard let line, let top = lineTops[line] else { return 0 }
        return min(HomeLayout.heroHeight - top, 0)
    }

    func pageMoved(to pageTop: CGFloat) {
        if self.pageTop != pageTop {
            self.pageTop = pageTop
        }
    }
}

/// The player and its buttons stay in their place while the page
/// scrolls: the rows go up over them, and they fade and shrink a little
/// into the background, gone a row further down.
///
/// A modifier of its own: it alone follows the scroll, so a frame of it
/// changes two numbers and builds nothing again.
struct StaysBehindPage: ViewModifier {
    @ObservedObject var scroll: HomeScroll
    /// Published only when the focus crosses the resting line.
    @ObservedObject var focus: HomeFocus
    /// Whole wherever the page stands: while a tune-in moves it unseen.
    var showsWhole = false

    func body(content: Content) -> some View {
        let faded: CGFloat = showsWhole ? 0
            : focus.isAboveRestingLine ? 1
            : Self.fading(pageTop: scroll.pageTop, restTop: scroll.restTop)
        content
            // Never quite gone: the focus engine skips what can't be seen,
            // and Up from the first row must reach the buttons.
            // One layer, faded whole: faded alone, the artwork let its
            // placeholder under it show through.
            .compositingGroup()
            .scaleEffect(1 - 0.12 * faded, anchor: anchor)
            .opacity(max(1 - faded, 0.02))
    }

    /// 0 with the page at rest, 1 once the row under the player is in
    /// focus: the rows then have the screen.
    static func fading(pageTop: CGFloat, restTop: CGFloat = 0) -> CGFloat {
        min(max((restTop - pageTop) / HomeLayout.restingRowsDrop, 0), 1)
    }

    /// Smaller towards the artwork's top left corner.
    private var anchor: UnitPoint {
        UnitPoint(x: HomeLayout.heroLeading / HomeLayout.screenWidth,
                  y: HomeLayout.heroContentTop / 1080)
    }
}

/// What Back does on the home screen (see `HomeBack`).
///
/// A modifier of its own: it alone follows `HomeTop` and whether a station
/// plays, so crossing the first row's edge, or playback starting and
/// stopping, does not redraw the rows.
private struct BackCommand: ViewModifier {
    @ObservedObject var top: HomeTop
    /// Not observed: it publishes many times a second, and Back's handler
    /// made again between a press's start and its end let the press
    /// through to the system, which left the app.
    let player: AudioPlayer
    let toTop: () -> Void
    let rest: () -> Void

    @State private var isPlaying = false

    func body(content: Content) -> some View {
        content
            .onExitCommand(perform: handler)
            .onReceive(
                player.$state.map(AudioPlayer.wantsToPlay(in:)).removeDuplicates()
            ) { isPlaying = $0 }
    }

    /// Nil leaves Back to the system, which leaves the app.
    private var handler: (() -> Void)? {
        switch HomeBack.action(
            isPastFirstRow: top.isPastFirstRow,
            isPlaying: isPlaying
        ) {
        case .rest: rest
        case .toTop: toTop
        case .leave: nil
        }
    }
}

/// What Back does on the home screen. While a station plays, wherever the
/// focus is, the resting screen at once: the video alone, or the radio's
/// resting screen, as the user asked ("when pressing it two times, go
/// directly in the video"; "keep it unitary"). Back there leaves the app,
/// any other press brings the screen back, the focus where it was. With
/// nothing playing, as in Apple's apps: from a row under the first one,
/// back to the top of the page; at the top, out of the app.
enum HomeBack: Equatable {
    /// The resting screen (the screensaver).
    case rest
    case toTop
    /// The system's: out of the app.
    case leave

    static func action(isPastFirstRow: Bool, isPlaying: Bool) -> HomeBack {
        if isPlaying { return .rest }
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

/// Where the home screen's focus is, or was last among the cards.
@MainActor
final class HomeFocus: ObservableObject {
    /// Whether a card has taken focus yet. Until one has, the top's
    /// buttons stay out of the focus's reach (see `HomeChrome`).
    @Published private(set) var hasReachedCard = false

    /// The card that held focus last in each row: where focus goes back
    /// to in that row.
    private(set) var lastCard: [StationShelf.ID: Int] = [:]
    /// The row of the card that held focus last.
    private(set) var lastShelf: StationShelf.ID?

    /// False while Settings or one of the hero's buttons holds focus.
    /// Published on the change only: the rows fade while the player holds
    /// the focus (`QuietUntilFocused`).
    @Published private(set) var isOnCard = true

    /// The line a station was played from: it rests under the player, and
    /// Down from the player goes back to it. Nil: the first line.
    @Published var restingLine: ShelfLine.ID?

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
        lineTookFocus(isAboveRestingLine: false)
    }

    /// A line over the one resting under the player holds the focus: the
    /// player keeps out of sight behind it. The page stands there less far
    /// from where it rests than a whole drop, so the player showed half
    /// through the rows (`StaysBehindPage`).
    @Published private(set) var isAboveRestingLine = false

    func lineTookFocus(isAboveRestingLine above: Bool) {
        guard above != isAboveRestingLine else { return }
        // Back on the player, it fades in as the page goes down to rest.
        withAnimation(.easeInOut(duration: 0.6)) { isAboveRestingLine = above }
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
                    categories: HomeShelves.categoryNames(
                        of: station.id, in: shelves
                    ),
                    itemTitle: isCurrent ? player.currentPlaylistItem?.title : nil,
                    showsVideo: isCurrent && player.isVideoContent,
                    hasScrubber: HomeHeroText.hasScrubber(
                        station, isCurrent: isCurrent, playsItem: player.currentPlaylistItem != nil
                    ),
                    subtitleIsButton: station.kind == .playlist
                )
            } else {
                Color.clear
            }
        }
        // Another station fades in over the last one (see `HomeHero`).
        .animation(Self.stationChange, value: hero?.station.id)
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
    private static let stationChange: Animation = .easeInOut(duration: 0.25)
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

/// The rows keep out of the eye while the player holds the focus: faded,
/// half under the screen's edge (`HomeLayout.restingRowsDrop`); the focus
/// coming down scrolls them up into view, larger.
private struct QuietUntilFocused: ViewModifier {
    @ObservedObject var focus: HomeFocus

    func body(content: Content) -> some View {
        content
            // A little larger in focus: the rows are the page now.
            .scaleEffect(focus.isOnCard ? HomeLayout.focusedRowsScale : 1, anchor: .topLeading)
            .opacity(focus.isOnCard ? 1 : 0.6)
            .animation(.spring(response: 0.5, dampingFraction: 0.85), value: focus.isOnCard)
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

/// Back on the player, the page goes back to its top: the player whole in
/// the middle, the rows resting under it. A modifier of its own, which
/// observes the focus the page itself keeps without observing.
private struct BackToPageTop: ViewModifier {
    @ObservedObject var focus: HomeFocus
    let scroll: HomeScroll
    let scrollToTop: () -> Void

    func body(content: Content) -> some View {
        content.onChange(of: focus.isOnCard) { _, onCard in
            // A tune-in moves the page itself (`HomeView.settleOnPlayer`).
            guard !onCard, !scroll.isSettling else { return }
            // Slow enough that the player fades in behind as it comes.
            withAnimation(.easeInOut(duration: 0.6)) {
                scrollToTop()
            }
        }
    }
}

/// Out of sight while the player holds the focus.
private struct HiddenWhileResting: ViewModifier {
    @ObservedObject var focus: HomeFocus
    let isHidden: Bool

    func body(content: Content) -> some View {
        content
            .opacity(isHidden && !focus.isOnCard ? 0 : 1)
            .animation(.easeInOut(duration: 0.35), value: focus.isOnCard)
    }
}

/// Comes in as the page scrolls to the first row: the rows resting under
/// the player show their stations only.
struct RevealsWithPage: ViewModifier {
    /// Nil: always shown.
    let scroll: HomeScroll?

    func body(content: Content) -> some View {
        if let scroll {
            content.modifier(Reveal(scroll: scroll))
        } else {
            content
        }
    }

    private struct Reveal: ViewModifier {
        @ObservedObject var scroll: HomeScroll

        func body(content: Content) -> some View {
            let shown = StaysBehindPage.fading(pageTop: scroll.pageTop, restTop: scroll.restTop)
            content
                .opacity(shown)
                .offset(y: 16 * (1 - shown))
        }
    }
}

/// Tells `HomeScroll` where a line's top stands in the page, whenever the
/// rows above it change.
private struct ReportsLineTop: ViewModifier {
    let line: ShelfLine.ID
    let scroll: HomeScroll

    func body(content: Content) -> some View {
        content.onGeometryChange(for: CGFloat.self) { proxy in
            proxy.frame(in: .named(HomeView.pageSpace)).minY
        } action: { top in
            scroll.lineTops[line] = top
        }
    }
}
