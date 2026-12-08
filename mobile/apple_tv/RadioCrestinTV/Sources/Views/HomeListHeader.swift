import SwiftUI

/// The list's buttons, in the top right corner on the brand's line: the
/// sleep timer and Settings.
///
/// Drawn over the page, not in it: the top of the page lies over the
/// scroller's upper edge, where tvOS gives focus to nothing (see
/// `HomeView`). Up from what plays, or from the first row when nothing
/// does, reaches it (`focusRequest`); once a row under the first one holds
/// the focus it fades out with the page's top, out of the focus's reach.
struct HomeListHeader: View {
    @ObservedObject var top: HomeTop
    let nightModes: NightModes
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

    private enum Item: Hashable { case sleep, settings }
    @FocusState private var focused: Item?

    var body: some View {
        let takesFocus = isActive && !top.isPastFirstRow
        HStack(alignment: .top, spacing: CircleControl.gap) {
            CornerSlot(name: SleepTimerButton.name(nightModes), isFocused: focused == .sleep) {
                SleepTimerButton(nightModes: nightModes)
                    .disabled(!takesFocus)
                    .focused($focused, equals: .sleep)
                    .onMoveCommand(perform: moved)
            }
            CornerSlot(name: "Setări", isFocused: focused == .settings) {
                CircleControl(
                    icon: "gearshape",
                    label: "Setări",
                    isFocusable: takesFocus,
                    size: HomeLayout.cornerButtonSide,
                    action: onOpenSettings
                )
                .focused($focused, equals: .settings)
                .onMoveCommand(perform: moved)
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
            focused = .settings
        }
        .onChange(of: focused) { _, item in
            if item != nil { onFocus() }
        }
    }

    private func moved(_ direction: MoveCommandDirection) {
        if direction == .down { onDown() }
    }
}
