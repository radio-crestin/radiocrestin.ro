import SwiftUI

/// Apple TV doesn't expose UIActivityViewController / ShareLink. Instead
/// we render a QR code the user can scan with their phone — same idea
/// as how Plex / Apple Music handle "share what's on screen".
struct ShareSheet: View {
    /// The sheet's title. Settings also opens web pages with it, which
    /// are not a station to share, under the name of their row.
    var heading = "Distribuie postul"
    /// The line under the title: the station's name. None for a page.
    var stationTitle: String?
    let url: URL
    let onDismiss: () -> Void


    var body: some View {
        ZStack {
            Color.black.opacity(0.85).ignoresSafeArea()
            VStack(spacing: Theme.Spacing.lg) {
                Text(heading)
                    .font(.system(size: 40, weight: .heavy))
                    .foregroundStyle(Theme.textPrimary)
                if let stationTitle {
                    Text(stationTitle)
                        .font(.system(size: 26))
                        .foregroundStyle(Theme.textSecondary)
                }

                QRCodeView(string: url.absoluteString)
                    .frame(width: 360, height: 360)
                    .padding(Theme.Spacing.lg)
                    .background(.white, in: RoundedRectangle(cornerRadius: 24))
                    .accessibilityLabel("Cod QR pentru \(stationTitle ?? heading)")

                Text(url.absoluteString)
                    .font(.system(size: 22, design: .monospaced))
                    .foregroundStyle(Theme.textTertiary)
                    // A URL is no label: the accessibility audit flags it
                    // as not human-readable. It is the line's value, read
                    // without its scheme.
                    .accessibilityLabel("Adresa paginii")
                    .accessibilityValue(Self.spokenAddress(of: url))

                Text("Scanează codul cu telefonul pentru a deschide linkul")
                    .font(.system(size: 22))
                    .foregroundStyle(Theme.textSecondary)

                DoneButton(isOnlyControl: true, action: onDismiss)
                    .padding(.top, Theme.Spacing.md)
            }
            .padding(Theme.Spacing.xxl)
            .background(Theme.surface, in: RoundedRectangle(cornerRadius: 28))
            // One shadow for the whole sheet. Applied to each child, it
            // shaded the QR code's white plate grey around the code, the
            // part scanning needs white.
            .compositingGroup()
            .shadow(radius: 40)
        }
        // The ✕ takes the focus itself (`isOnlyControl`), which makes
        // `onExitCommand` (scope-relative) fire on Menu.
        .focusSection()
        .onExitCommand(perform: onDismiss)
    }

    /// `url` as VoiceOver reads it: without "https://", which it would
    /// spell out letter by letter.
    static func spokenAddress(of url: URL) -> String {
        let address = url.absoluteString
        guard let scheme = url.scheme, address.hasPrefix(scheme + "://")
        else { return address }
        return String(address.dropFirst(scheme.count + 3))
    }
}
