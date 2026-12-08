import SwiftUI

/// The list's buttons, in the top right corner on the brand's line: what
/// plays, its logo and name under "Se aude acum", which opens its station
/// page (the user: "on the homescreen, you should have an item to get back
/// to the current selected playing"), and Settings.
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
        let station = appState.homeHero(in: shelves)?.station
        let hasStation = station != nil
        let takesFocus = isActive && !top.isPastFirstRow
        HStack(alignment: .top, spacing: CircleControl.gap) {
            if let station {
                NowPlayingButton(station: station, action: onOpenStation)
                    .disabled(!takesFocus)
                    .focused($focused, equals: .nowPlaying)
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

/// What plays, as a capsule on the list's top line: the station's logo,
/// "Se aude acum" and its name. A press opens its station page.
private struct NowPlayingButton: View {
    let station: Station
    let action: () -> Void

    private static let height = HomeLayout.cornerButtonSide
    private static let artworkSide: CGFloat = 44
    private static let nameWidth: CGFloat = 320

    var body: some View {
        Button(action: action) {
            HStack(spacing: 14) {
                StationArtwork(
                    station: station,
                    cornerRadius: 10,
                    targetSize: CGSize(width: Self.artworkSide, height: Self.artworkSide)
                )
                VStack(alignment: .leading, spacing: 0) {
                    Label("Se aude acum", systemImage: "waveform")
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(.secondary)
                        .labelStyle(.titleAndIcon)
                    Text(station.title)
                        .font(.system(size: 22, weight: .semibold))
                        .lineLimit(1)
                        .frame(maxWidth: Self.nameWidth, alignment: .leading)
                        .fixedSize(horizontal: true, vertical: false)
                }
            }
            .padding(.leading, (Self.height - Self.artworkSide) / 2)
            .padding(.trailing, 22)
            .frame(height: Self.height)
        }
        .circleButtonStyle()
        .buttonBorderShape(.capsule)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Se aude acum: \(station.title)")
        .accessibilityAddTraits(.isButton)
    }
}
