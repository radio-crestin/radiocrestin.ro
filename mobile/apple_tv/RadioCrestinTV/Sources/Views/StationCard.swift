import SwiftUI
import UIKit

/// Single station tile of the home screen's rows: the artwork, with the
/// station's name and song under it.
///
/// A tvOS lockup, as in Apple's apps: the `.borderless` style leaves the
/// focus to the artwork, which the system lifts, enlarges and lights
/// (`.hoverEffect(.highlight)`), while the caption stays on the page under
/// it. The `.card` style before it put the whole tile on a platter that
/// turned light grey under the white caption on focus, which was hard to
/// read. We do add corner badges: one on the current station's card, brand
/// pink while it plays, and a heart on the listener's favourites.
struct StationCard: View {
    let station: Station
    let playback: Playback
    let isFavorite: Bool
    /// Off in "Favorite", where the heart would mark every card.
    var showsFavoriteBadge = true
    /// While the card is being moved along "Favorite" (see
    /// `FavoriteMove`): the sides it can still go to, each marked by an
    /// arrow on the artwork. Nil for any other card.
    var moveSides: MoveSides? = nil
    let onSelect: () -> Void

    /// The sides a card being moved can go to: not past the row's ends.
    struct MoveSides: Equatable {
        let left: Bool
        let right: Bool
    }

    /// Whether the card is the current station's, and whether that plays
    /// or is paused.
    enum Playback: Equatable {
        /// Any other station's card: no badge.
        case notCurrent
        case playing
        case paused

        /// `isPaused` describes the current station, so it marks only
        /// that station's card.
        init(isCurrent: Bool, isPaused: Bool) {
            if !isCurrent {
                self = .notCurrent
            } else {
                self = isPaused ? .paused : .playing
            }
        }
    }

    var body: some View {
        Button(action: onSelect) {
            VStack(alignment: .leading, spacing: Self.captionGap) {
                ZStack(alignment: .topTrailing) {
                    artwork
                    // Kind badge in the top-left corner so TV and playlist
                    // stations are distinguishable at a glance in a row.
                    // Radio (the default) renders nothing.
                    kindBadge
                        .padding(8)
                        .frame(maxWidth: .infinity, maxHeight: .infinity,
                               alignment: .topLeading)
                    // The badges stay in the label and are only hidden:
                    // one taken out of a focused card (unfavourited from
                    // its menu, or another station playing) left the card
                    // without accessibility focus. The button's value
                    // tells VoiceOver what they show.
                    Image(systemName: "heart.fill")
                        .font(.system(size: 18))
                        .foregroundStyle(Theme.primary)
                        .frame(width: Self.badgeSide, height: Self.badgeSide)
                        .background(.black.opacity(0.55), in: Circle())
                        .padding(8)
                        .opacity(showsHeart ? 1 : 0)
                        .accessibilityHidden(true)
                    // Left of the heart when both show: in the same corner
                    // it covered the heart, leaving a dark crescent of its
                    // circle.
                    playingBadge
                        .padding(8)
                        .offset(x: showsHeart ? -(Self.badgeSide + 6) : 0)
                        .opacity(playback == .notCurrent ? 0 : 1)
                        .accessibilityHidden(true)
                        .animation(Self.badgeChange, value: playback)
                    moveArrows
                }
                // The badges are clipped with the artwork, so they ride
                // the lift with it.
                .clipShape(RoundedRectangle(cornerRadius: Self.cornerRadius))
                // Under the lift, so the shadow rides it too.
                .modifier(CardShadow())
                .modifier(FocusGrowth())
                .hoverEffect(.highlight)
                StationCardCaption(
                    title: station.title,
                    subtitle: station.cardSubtitle
                )
            }
            // The row owns the card's width.
            .frame(maxWidth: .infinity)
        }
        .buttonStyle(.borderless)
        // The value says "favorit" in "Favorite" too, where the heart is
        // not drawn.
        .accessibilityValue(Self.accessibilityState(
            playback: playback,
            isFavorite: isFavorite,
            isBeingMoved: moveSides != nil
        ))
        // A press plays the station or opens Now Playing, by its state;
        // it leaves a card being moved where it stands.
        .accessibilityHint(
            moveSides == nil
                ? HomeHeroText.press(kind: station.kind, playback: playback)
                : "Apasă pentru a lăsa postul aici"
        )
    }

    private var showsHeart: Bool { isFavorite && showsFavoriteBadge }

    /// The card's height at `width`: the square artwork, then the caption.
    /// A row gives its scroller this height up front. Left to measure its
    /// cards, a row that had just come on screen (the first favorite)
    /// stood a caption short for a moment, and the row under it, sent
    /// under the hero meanwhile, stopped 76 pt short of its place.
    static func height(width: CGFloat) -> CGFloat {
        width + captionGap + StationCardCaption.height
    }

    /// What the corner badges show, for VoiceOver: "se redă acum" or "în
    /// pauză", "favorit", both (in the badges' order, left to right) or
    /// nothing. A card being moved says so first.
    static func accessibilityState(
        playback: Playback,
        isFavorite: Bool,
        isBeingMoved: Bool = false
    ) -> String {
        let current: String? = switch playback {
        case .notCurrent: nil
        case .playing: "se redă acum"
        case .paused: "în pauză"
        }
        return [
            isBeingMoved ? "se mută" : nil,
            current,
            isFavorite ? "favorit" : nil,
        ]
        .compactMap { $0 }
        .joined(separator: ", ")
    }

    /// An arrow at each side of the artwork a card being moved can go to.
    /// Hidden, not left out, like the badges.
    private var moveArrows: some View {
        HStack {
            moveArrow("chevron.left", shows: moveSides?.left == true)
            Spacer(minLength: 0)
            moveArrow("chevron.right", shows: moveSides?.right == true)
        }
        .padding(8)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .accessibilityHidden(true)
        .animation(Self.badgeChange, value: moveSides)
    }

    private func moveArrow(_ symbol: String, shows: Bool) -> some View {
        Image(systemName: symbol)
            .font(.system(size: 18, weight: .bold))
            .foregroundStyle(.white)
            .frame(width: Self.badgeSide, height: Self.badgeSide)
            .background(Self.pausedFill, in: Circle())
            .opacity(shows ? 1 : 0)
    }

    private var artwork: some View {
        // Square artwork that follows the card's width. `StationArtwork`
        // crops the picture to this square, so a landscape song cover
        // can't widen the card or spill into its neighbour. Square
        // corners: the lockup's clip shape rounds them, badges included.
        StationArtwork(
            station: station,
            cornerRadius: 0,
            focusScale: HomeLayout.tileLift
        )
        .aspectRatio(1, contentMode: .fit)
    }

    /// The side of the heart's circle and of the playing badge's.
    private static let badgeSide: CGFloat = 36

    private static let cornerRadius: CGFloat = Theme.Radius.lg

    /// Between the artwork and the station's name.
    private static let captionGap: CGFloat = 14

    /// The current station's badge appearing, going, or turning paused.
    private static let badgeChange: Animation = .easeInOut(duration: 0.2)

    /// The paused badge's fill: the heart's dark circle.
    private static let pausedFill = Color.black.opacity(0.55)

    /// Small corner badge marking TV / playlist stations. Radio stations
    /// (the default) get none, keeping the common case visually clean.
    @ViewBuilder
    private var kindBadge: some View {
        switch station.kind {
        case .tv:
            HStack(spacing: 5) {
                Image(systemName: "tv")
                    .font(.system(size: 13, weight: .bold))
                Text("TV")
                    .font(.system(size: 13, weight: .heavy))
            }
            .foregroundStyle(.white)
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(Theme.primary, in: Capsule())
        case .playlist:
            Image(systemName: "list.and.film")
                .font(.system(size: 14, weight: .bold))
                .foregroundStyle(.white)
                .padding(7)
                .background(.black.opacity(0.6), in: Circle())
        case .radio:
            EmptyView()
        }
    }

    /// The current station's marker. Only TV stations — which really are
    /// a live broadcast — carry the word "LIVE". Radio and playlist
    /// stations get a wordless badge (radio isn't labelled LIVE; playlists
    /// are on-demand), so it still marks the current tile without
    /// mislabeling it.
    ///
    /// Paused, the badge stays in its place, as Apple Music keeps marking
    /// the current song while it is paused: a pause sign on the heart's
    /// dark circle instead of the pink waveform, so the sign tells the
    /// two apart, not the colour alone.
    @ViewBuilder
    private var playingBadge: some View {
        let isPaused = playback == .paused
        let symbol = isPaused ? "pause.fill" : "waveform"
        let fill = isPaused ? Self.pausedFill : Theme.primary
        if station.kind == .tv {
            HStack(spacing: 4) {
                Image(systemName: symbol)
                    .font(.system(size: 14, weight: .bold))
                    .contentTransition(.symbolEffect(.replace))
                    // As wide as the waveform, so pausing keeps the
                    // capsule's size.
                    .frame(width: 18)
                Text("LIVE")
                    .font(.system(size: 14, weight: .heavy))
            }
            .foregroundStyle(.white)
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(fill, in: Capsule())
            // As tall as the heart's circle, so the capsule centres on it.
            .frame(height: Self.badgeSide)
        } else {
            Image(systemName: symbol)
                .font(.system(size: 16, weight: .bold))
                .contentTransition(.symbolEffect(.replace))
                // The waveform ripples while the station plays, as the
                // system animates its own symbols.
                .symbolEffect(
                    .variableColor.iterative.reversing,
                    options: .repeating,
                    isActive: !isPaused
                )
                .foregroundStyle(.white)
                .frame(width: Self.badgeSide, height: Self.badgeSide)
                .background(fill, in: Circle())
        }
    }
}

/// The shadow under a card's artwork, as under an app on tvOS's Home
/// Screen: a close one while the card rests on the page, a deeper one
/// further down while it is lifted in focus.
///
/// Two pictures of a shadow, drawn once and shared by every card; the
/// focus fades one into the other. A `.shadow` on the artwork was drawn
/// again for every card at every frame: on an Apple TV 4K of 2017 the
/// scrolling page took 141 passes off screen a frame, against 18 without
/// the shadows, and 160 frames in 28 s came late (Instruments, Animation
/// Hitches, 2026-12-03).
///
/// A modifier of its own so it can read the card's focus (see
/// `StationCardCaption`).
private struct CardShadow: ViewModifier {
    @Environment(\.isFocused) private var isFocused

    func body(content: Content) -> some View {
        content.background {
            ZStack {
                picture(.resting).opacity(isFocused ? 0 : 1)
                picture(.lifted).opacity(isFocused ? 1 : 0)
            }
            .animation(Self.focusChange, value: isFocused)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
    }

    /// The picture around the artwork: it runs past it by its margin.
    private func picture(_ shadow: CardShadowPicture) -> some View {
        Image(uiImage: shadow.image)
            .resizable()
            .padding(-shadow.margin)
    }

    /// As long as the system takes to lift the artwork.
    private static let focusChange: Animation = .easeOut(duration: 0.2)
}

/// A picture of the shadow a card's artwork casts.
private enum CardShadowPicture: CaseIterable {
    /// Under a card that rests on the page.
    case resting
    /// Under the card in focus, which the system lifts.
    case lifted

    /// How far the shadow spreads, as the radius of a SwiftUI shadow.
    private var radius: CGFloat { self == .resting ? 12 : 30 }
    /// How far under the artwork it falls.
    private var drop: CGFloat { self == .resting ? 8 : 26 }
    private var opacity: CGFloat { self == .resting ? 0.5 : 0.7 }

    /// The room the picture takes around the artwork: all that shows of
    /// the blur, three times its radius, and the drop.
    var margin: CGFloat { radius * 3 + drop }

    var image: UIImage { Self.images[self] ?? UIImage() }

    private static let images: [CardShadowPicture: UIImage] =
        Dictionary(uniqueKeysWithValues: allCases.map { ($0, $0.drawn()) })

    /// A point to a pixel: a blur has nothing finer to show, and the
    /// screen's scale would take four times the memory.
    private func drawn() -> UIImage {
        let side = HomeLayout.tileSide
        let whole = side + 2 * margin
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = false
        let renderer = UIGraphicsImageRenderer(
            size: CGSize(width: whole, height: whole), format: format
        )
        return renderer.image { context in
            // A little inside the artwork's edge, so nothing of the
            // black shape itself shows around its rounded corners.
            let shape = CGRect(x: margin, y: margin, width: side, height: side)
                .insetBy(dx: Self.inset, dy: Self.inset)
            let path = UIBezierPath(
                roundedRect: shape, cornerRadius: Theme.Radius.lg
            )
            context.cgContext.setShadow(
                offset: CGSize(width: 0, height: drop),
                // Core Graphics counts the blur at twice the radius.
                blur: radius * 2,
                color: UIColor.black.withAlphaComponent(opacity).cgColor
            )
            UIColor.black.setFill()
            path.fill()
        }
    }

    private static let inset: CGFloat = 2
}

/// Station name and subtitle under the card's artwork.
///
/// A view of its own so it can read the card's focus: inside a `Button`'s
/// label, `\.isFocused` describes that button, while `StationCard` itself
/// sits outside it and would always read `false`. Both lines brighten on
/// the focused card and move down with the artwork's lower edge, which
/// the lift pushes out; the others stay dimmer, so the focused station
/// stands out by its caption too.
///
/// tvOS text sizes: the name in Caption 1 (25 pt), the song in Caption 2
/// (23 pt, tvOS's smallest text style). Each is one line, cut at the
/// end.
///
/// The focused card shows its name in full, still on one line, so sister
/// stations cut alike ("Radio Philadelphia M…" for Melbourne and Mansuè)
/// can be told apart there: its caption is as wide as the lifted
/// artwork, and a name too long even for that is set smaller (see
/// `focusedNameScale`).
///
/// A cut line scrolled on the focused card at first, as tvOS scrolls a
/// label in Apple's apps. Both lines moved at once, cut at both ends of
/// the card, and the name could only be read by waiting for it to come
/// round: it read as broken text. Then the name took a second line,
/// which left one short word alone on it ("Radio Vestea / Buna") and
/// made the focused caption a line taller than the others.
///
/// The caption is drawn twice, as it rests and as the focused card
/// shows it, and focus fades from one to the other while both move with
/// the artwork. One caption that changed its lines on focus changed
/// them at once: the cut name jumped to the whole one.
private struct StationCardCaption: View {
    let title: String
    /// Radio: the current song (blank when none). TV / playlist carry no
    /// now-playing song, so they pass a typed label instead.
    let subtitle: String
    @Environment(\.isFocused) private var isFocused
    /// Declared so the captions are drawn again when Bold Text (Settings ›
    /// Accessibility) is turned on or off: the UIKit system fonts below
    /// turn bolder by themselves under it, as a SwiftUI font does.
    @Environment(\.legibilityWeight) private var legibilityWeight

    var body: some View {
        lines(focused: false)
            .frame(maxWidth: .infinity, alignment: .leading)
            .opacity(isFocused ? 0 : 1)
            .overlay(alignment: .topLeading) {
                lines(focused: true)
                    .frame(width: Self.focusedWidth, alignment: .leading)
                    .opacity(isFocused ? 1 : 0)
            }
            .frame(height: Self.height, alignment: .top)
            // With the lifted artwork's lower left corner.
            .offset(
                x: isFocused ? -HomeLayout.tileLiftOverhang : 0,
                y: isFocused ? HomeLayout.tileLiftOverhang : 0
            )
            .animation(Self.focusChange, value: isFocused)
            // Drawn twice, read once. Left to the lines, the card lost
            // its name for VoiceOver: the faded ones are not read.
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(
                subtitle.isEmpty ? title : "\(title), \(subtitle)"
            )
    }

    /// The caption as it rests, or as the focused card shows it.
    private func lines(focused: Bool) -> some View {
        VStack(alignment: .leading, spacing: Self.lineGap) {
            Text(title)
                .font(Font(titleFont))
                .foregroundStyle(
                    focused ? Theme.textPrimary : Theme.cardTitle
                )
                .lineLimit(1)
                .allowsTightening(focused || restingNameTightens)
                .minimumScaleFactor(focused ? Self.focusedNameScale : 1)
                // A smaller name stands on the same line, over a song
                // that does not move.
                .frame(height: nameHeight, alignment: .bottomLeading)
            // Laid out even without a song (blank), so every card in a
            // row is as tall as its neighbours and their tops line up; a
            // card also keeps its height when its song comes and goes.
            Text(subtitle.isEmpty ? " " : subtitle)
                .font(Font(subtitleFont))
                .foregroundStyle(
                    focused ? Theme.cardSubtitleFocused : Theme.cardSubtitle
                )
                .lineLimit(1)
        }
    }

    /// Whether the resting name has its letters set closer: only a
    /// name a few points too long, which then keeps its last letters
    /// ("Radio Vestea Buna" was cut by 3 pt). A longer one is cut all
    /// the same, and tightened it stood a little off the focused
    /// caption's letters, which showed double while one faded into the
    /// other.
    private var restingNameTightens: Bool {
        let width = (title as NSString)
            .size(withAttributes: [.font: titleFont]).width
        return width <= HomeLayout.tileSide * Self.tightening
    }

    /// How much longer than the card a name may be for tightening to
    /// make it fit.
    private static let tightening: CGFloat = 1.03

    /// The focused caption runs from one edge of the lifted artwork to
    /// the other, past the card's own: 38 pt more for the name.
    private static var focusedWidth: CGFloat {
        HomeLayout.tileSide + 2 * HomeLayout.tileLiftOverhang
    }

    /// How small the focused card's name may be set to stand on one
    /// line. Of the 70 names in the catalog, 51 fit the lifted artwork's
    /// width as they are and the others need 0.99 to 0.73 of the size,
    /// the longest being "Radio Philadelphia Melbourne": at 0.75 it was
    /// cut ("…Melbou…"). A longer one yet is cut at the end.
    private static let focusedNameScale: CGFloat = 0.7

    /// As long as the system takes to lift the artwork.
    private static let focusChange: Animation = .easeOut(duration: 0.2)

    /// UIKit fonts, which tell how tall a line is. Asked for the next
    /// weight under Bold Text, they came two weights up (tvOS 27: Black
    /// titles, Heavy songs) and cut more captions.
    private var titleFont: UIFont {
        UIFont.systemFont(ofSize: 25, weight: .semibold)
    }

    private var subtitleFont: UIFont {
        UIFont.systemFont(ofSize: 23, weight: .regular)
    }

    private static let lineGap: CGFloat = 4

    /// The name's line, a whole number of points as SwiftUI lays a line
    /// of text out.
    private var nameHeight: CGFloat {
        titleFont.lineHeight.rounded(.up)
    }

    /// The height of the caption's two lines.
    static var height: CGFloat {
        let caption = StationCardCaption(title: "", subtitle: "")
        return caption.nameHeight
            + lineGap
            + caption.subtitleFont.lineHeight.rounded(.up)
    }
}

/// Grows the focused card's artwork a little more than the system's lift
/// (`HomeLayout.tileFocusGrowth`), in the system's own motion: the
/// highlight's light and tilt still ride on top.
private struct FocusGrowth: ViewModifier {
    /// The card's button: the modifier sits in its label.
    @Environment(\.isFocused) private var isFocused

    func body(content: Content) -> some View {
        content
            .scaleEffect(isFocused ? HomeLayout.tileFocusGrowth : 1)
            .animation(.easeOut(duration: 0.2), value: isFocused)
    }
}
