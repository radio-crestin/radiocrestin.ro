import SwiftUI

/// The list's button, in the top right corner on the brand's line:
/// Settings, with the fireplace in the menu that opens under it (unless
/// hidden in Settings or the station is a video), as on the station page.
/// The sleep timer is the station page's (the user: "on homepage, don't
/// display the sleep button.. only in the station").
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

    private enum Item: Hashable { case settings, fireplace, fireplaceSound, allSettings }
    @FocusState private var focused: Item?
    @ObservedObject private var fireplace = Fireplace.shared.settings
    @ObservedObject private var fire = Fireplace.shared
    /// A press on Settings opened its menu (`HomeChrome.isMenuOpen`).
    @State private var isMenuOpen = false

    var body: some View {
        let takesFocus = isActive && !top.isPastFirstRow
        let rows = menuRows
        VStack(alignment: .trailing, spacing: CornerMenuLayout.gap) {
            CornerSlot(name: "Setări", isFocused: focused == .settings && !showsMenu) {
                CircleControl(
                    icon: "gearshape",
                    label: "Setări",
                    isFocusable: takesFocus,
                    size: HomeLayout.cornerButtonSide
                ) {
                    pressSettings(rows)
                }
                .focused($focused, equals: .settings)
                .onMoveCommand { direction in
                    // Down: into the open menu, else to the list.
                    if direction == .down, showsMenu, let first = rows.first {
                        focused = first
                    } else {
                        moved(direction)
                    }
                }
            }
            // In the layout under Settings, as on the station page.
            if showsMenu, takesFocus, !rows.isEmpty {
                CornerMenuPanel { menu(rows) }
                    .focusSection()
                    .transition(.cornerMenu)
            }
        }
        .animation(.cornerMenu, value: showsMenu)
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
            // Out of Settings and its menu, the menu closes.
            if item == nil { isMenuOpen = false }
        }
    }

    /// A press on Settings opens its menu on its first row, or closes it;
    /// with no menu (the fireplace hidden), all the settings at once.
    private func pressSettings(_ rows: [Item]) {
        guard let first = rows.first else { return onOpenSettings() }
        guard !showsMenu else {
            isMenuOpen = false
            return
        }
        isMenuOpen = true
        Task { @MainActor in
            if isMenuOpen { focused = first }
        }
    }

    private func moved(_ direction: MoveCommandDirection) {
        if direction == .down { onDown() }
    }

    /// The menu under Settings, as on the station page (`HomeChrome`):
    /// here only the fireplace, when it can show, and all the settings.
    /// Without the fireplace there is nothing to open.
    private var menuRows: [Item] {
        guard fire.showsButton else { return [] }
        // The fire's sound, while it burns.
        return fireplace.isOn ? [.fireplace, .fireplaceSound, .allSettings]
                              : [.fireplace, .allSettings]
    }

    private var showsMenu: Bool {
        isMenuOpen && focused != nil
    }

    @ViewBuilder
    private func menu(_ rows: [Item]) -> some View {
        ForEach(rows, id: \.self) { row in
            Group {
                if row == .fireplace {
                    FireplaceMenuRow(settings: fireplace)
                } else if row == .fireplaceSound {
                    FireplaceSoundMenuRow(settings: fireplace)
                } else {
                    CornerMenuRow(icon: "gearshape", title: "Toate setările",
                                  action: onOpenSettings)
                }
            }
            .focused($focused, equals: row)
            .onMoveCommand { menuMoved($0, from: row, rows: rows) }
            // Back: the menu closes, the focus on Settings.
            .onExitCommand {
                isMenuOpen = false
                focused = .settings
            }
        }
    }

    /// Along the rows one at a time, as on the station page: Up from the
    /// first goes back to Settings, Down from the last goes to the list;
    /// sideways stays in the menu.
    private func menuMoved(_ direction: MoveCommandDirection, from row: Item, rows: [Item]) {
        guard let index = rows.firstIndex(of: row) else { return }
        switch direction {
        case .up:
            focused = index > 0 ? rows[index - 1] : .settings
        case .down where index < rows.count - 1:
            focused = rows[index + 1]
        case .down:
            onDown()
        case .left, .right:
            focused = row
        @unknown default:
            break
        }
    }
}
