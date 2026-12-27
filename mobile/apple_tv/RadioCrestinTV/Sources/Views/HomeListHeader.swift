import SwiftUI

/// The list's button, in the top right corner on the brand's line:
/// Settings, which a press opens at once (the user: "on hoemapge, the
/// settings button will open directly the settings page"). The fireplace
/// and the sleep timer are the station page's, in its Settings menu.
///
/// Drawn over the page, not in it: the top of the page lies over the
/// scroller's upper edge, where tvOS gives focus to nothing (see
/// `HomeView`). Up from what plays, or from the first row when nothing
/// does, reaches it (`focusRequest`); once a row under the first one holds
/// the focus it fades out with the page's top, out of the focus's reach.
struct HomeListHeader: View {
    @ObservedObject var top: HomeTop
    /// The list shows, and no favorite is being moved.
    let isActive: Bool
    /// Changed when its buttons should take the focus.
    let focusRequest: UUID?
    let onOpenSettings: () -> Void
    /// One of its buttons took the focus.
    let onFocus: () -> Void
    /// Down: what plays, under the brand, which tvOS passes over for the
    /// cards under the corner.
    let onDown: () -> Void

    @FocusState private var isFocused: Bool

    var body: some View {
        let takesFocus = isActive && !top.isPastFirstRow
        CornerSlot(name: "Setări", isFocused: isFocused) {
            CircleControl(
                icon: "gearshape",
                label: "Setări",
                isFocusable: takesFocus,
                size: HomeLayout.cornerButtonSide,
                action: onOpenSettings
            )
            .focused($isFocused)
            .onMoveCommand { direction in
                if direction == .down { onDown() }
            }
        }
        .padding(.trailing, HomeLayout.margin)
        .padding(.top, HomeLayout.topBarTop)
        .frame(maxWidth: .infinity, alignment: .topTrailing)
        .focusSection()
        .frame(maxHeight: .infinity, alignment: .top)
        .brandInCorner()
        .opacity(top.isPastFirstRow ? 0 : 1)
        .animation(HomeTop.change, value: top.isPastFirstRow)
        .accessibilityHidden(!takesFocus)
        .onChange(of: focusRequest) { _, _ in
            guard takesFocus else { return }
            isFocused = true
        }
        .onChange(of: isFocused) { _, focused in
            if focused { onFocus() }
        }
    }
}
