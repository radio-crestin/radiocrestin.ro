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
    /// The song heard, shared with the station: its name and artist lead.
    var song: StationShare.Song?
    let url: URL
    let onDismiss: () -> Void


    var body: some View {
        ZStack {
            Color.black.opacity(0.85).ignoresSafeArea()
            VStack(spacing: Theme.Spacing.lg) {
                Text(heading)
                    .font(.system(size: 40, weight: .heavy))
                    .foregroundStyle(Theme.textPrimary)
                if let song {
                    songLines(song)
                } else if let stationTitle {
                    Text(stationTitle)
                        .font(.system(size: 26))
                        .foregroundStyle(Theme.textSecondary)
                }

                QRCodeView(string: url.absoluteString)
                    .frame(width: 360, height: 360)
                    .padding(Theme.Spacing.lg)
                    .background(.white, in: RoundedRectangle(cornerRadius: 24))
                    .accessibilityLabel("Cod QR pentru \(subject)")
                    // The link isn't written on screen: VoiceOver reads it
                    // with the code, without its scheme.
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

    /// The song, its artist and the station it plays on.
    private func songLines(_ song: StationShare.Song) -> some View {
        VStack(spacing: Theme.Spacing.xs) {
            Text(song.title)
                .font(.system(size: 30, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(2)
                .multilineTextAlignment(.center)
            Text(Self.songByline(artist: song.artist, station: stationTitle))
                .font(.system(size: 24))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
        }
        .frame(maxWidth: 720)
    }

    /// What the code opens, for VoiceOver.
    private var subject: String {
        guard let song else { return stationTitle ?? heading }
        return [song.title, stationTitle.map { "pe \($0)" }]
            .compactMap { $0 }
            .joined(separator: " ")
    }

    /// "Artist · Station", either alone when the other is missing.
    static func songByline(artist: String, station: String?) -> String {
        [artist, station ?? ""].filter { !$0.isEmpty }.joined(separator: " · ")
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

/// The share sheet of a station: the song heard when it opened, or the
/// station alone. It keeps the link it opened with, so the code does not
/// change under the phone's camera when the next song starts.
struct StationShareSheet: View {
    @State private var share: StationShare?
    let onDismiss: () -> Void

    init(station: Station, onDismiss: @escaping () -> Void) {
        _share = State(initialValue: StationShare(station: station))
        self.onDismiss = onDismiss
    }

    var body: some View {
        if let share {
            ShareSheet(
                heading: share.song == nil ? "Distribuie postul" : "Distribuie melodia",
                stationTitle: share.stationTitle,
                song: share.song,
                url: share.url,
                onDismiss: onDismiss
            )
        }
    }
}
