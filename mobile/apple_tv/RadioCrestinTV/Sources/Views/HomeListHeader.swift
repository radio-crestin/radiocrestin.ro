import SwiftUI

/// The list's buttons, in the top right corner on the brand's line: "Se
/// aude acum", which opens the station page of what plays, and Settings.
///
/// Drawn over the page, not in it: the top of the page lies over the
/// scroller's upper edge, where tvOS gives focus to nothing (see
/// `HomeView`). Up from the first row reaches it (`focusRequest`); once
/// a row under the first one holds the focus it fades out with the page's
/// top, out of the focus's reach.
struct HomeListHeader: View {
    @ObservedObject var appState: AppState
    @ObservedObject var top: HomeTop
    let shelves: [StationShelf]
    let nightModes: NightModes
    /// The list shows, and no favorite is being moved.
    let isActive: Bool
    /// Changed when its buttons should take the focus.
    let focusRequest: UUID?
    let onOpenStation: () -> Void
    let onOpenSettings: () -> Void
    /// One of its buttons took the focus.
    let onFocus: () -> Void

    private enum Item: Hashable { case nowPlaying, settings }
    @FocusState private var focused: Item?

    var body: some View {
        let hasStation = appState.homeHero(in: shelves) != nil
        let takesFocus = isActive && !top.isPastFirstRow
        HStack(alignment: .top, spacing: CircleControl.gap) {
            if hasStation {
                CornerSlot(name: "Se aude acum", isFocused: focused == .nowPlaying) {
                    CircleControl(
                        icon: "waveform",
                        label: "Se aude acum",
                        isFocusable: takesFocus,
                        size: HomeLayout.cornerButtonSide,
                        action: onOpenStation
                    )
                    .focused($focused, equals: .nowPlaying)
                }
            }
            CornerSlot(name: "Setări", isFocused: focused == .settings) {
                SettingsMenuButton(nightModes: nightModes, onOpenSettings: onOpenSettings)
                    .disabled(!takesFocus)
                    .focused($focused, equals: .settings)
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
            focused = hasStation ? .nowPlaying : .settings
        }
        .onChange(of: focused) { _, item in
            if item != nil { onFocus() }
        }
    }
}
