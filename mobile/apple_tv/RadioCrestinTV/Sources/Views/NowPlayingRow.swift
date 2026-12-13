import SwiftUI

/// What plays, first on the list, above its rows (the user: "integrate
/// what's playing now above for you, aligned to left and that's easy to
/// focus and tap on it", "more native to the apple tvos ui"): a card of
/// tvOS's own, of frosted glass, with the song's picture, the artist and
/// the station over the song. A press opens the station's page, play in
/// focus.
struct NowPlayingRow: View {
    let station: Station
    @ObservedObject var player: AudioPlayer
    let action: () -> Void

    private static let side = HomeLayout.nowPlayingSide
    private static let inset = HomeLayout.nowPlayingInset
    static let width: CGFloat = 780
    static var height: CGFloat { side + 2 * inset }

    var body: some View {
        let title = NowPlayingLines.song(station, player: player)
        let artist = NowPlayingLines.artist(station)
        // tvOS's own card: it lifts, shines and tilts with the thumb in
        // focus, as the TV app's do.
        Button(action: action) {
            HStack(spacing: 24) {
                NowPlayingArtwork(station: station, player: player, side: Self.side,
                                  cornerRadius: 12)
                    .shadow(color: .black.opacity(0.35), radius: 10, y: 4)
                lines(title: title, artist: artist)
                    .id(title + artist)
                    .transition(.opacity)
                Spacer(minLength: 0)
            }
            .padding(Self.inset)
            .frame(width: Self.width, height: Self.height)
            .background { backdrop }
            .animation(.easeInOut(duration: 0.4), value: title + artist)
            // Another station is a cut, also when the list shows again
            // under a closing station page; a new song fades.
            .cutsOnStationChange(station.id)
        }
        .buttonStyle(.card)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(accessibilityText(title: title, artist: artist))
        .accessibilityAddTraits(.isButton)
    }

    private func lines(title: String, artist: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                PlayingBars(isPlaying: player.wantsToPlay, height: 14, color: .white)
                Text(player.wantsToPlay ? "Se aude acum" : "În pauză")
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(.white.opacity(0.75))
            }
            // The artist and the station over the song, as on the station's
            // page (the user: "show the artist ABOVE the song title").
            Text([artist, station.title].filter { !$0.isEmpty }.joined(separator: " · "))
                .font(.system(size: 22))
                .foregroundStyle(.white.opacity(0.75))
                .lineLimit(1)
            // Blank without a song, its line kept: the station's name
            // stands once, on the line above (it was said twice).
            MarqueeText(text: title.isEmpty ? " " : title, font: .system(size: 30, weight: .bold))
                .foregroundStyle(.white)
        }
    }

    /// tvOS's frosted glass, darkened a little so the words read over
    /// any picture behind the list (station logos are mostly white, which
    /// a blur of the picture itself turned into a white card).
    private var backdrop: some View {
        Rectangle()
            .fill(.regularMaterial)
            .overlay(Color.black.opacity(0.25))
            .accessibilityHidden(true)
    }

    private func accessibilityText(title: String, artist: String) -> String {
        guard !title.isEmpty else { return "Se aude acum: \(station.title)" }
        let song = artist.isEmpty ? title : "\(title), \(artist)"
        return "Se aude acum: \(song), pe \(station.title)"
    }
}

/// What the now-playing blocks say: the song (a playlist's item) and its
/// artist, each empty without one.
enum NowPlayingLines {
    /// The song, or the playlist's item; empty without one.
    @MainActor
    static func song(_ station: Station, player: AudioPlayer) -> String {
        #if DEBUG
        if let title = DebugLaunch.songTitle { return title }
        #endif
        if station.kind == .playlist {
            return player.currentPlaylistItem?.title ?? ""
        }
        return station.songTitle
    }

    static func artist(_ station: Station) -> String {
        #if DEBUG
        if let artist = DebugLaunch.songArtist { return artist }
        #endif
        return station.kind == .playlist ? "" : station.songArtist
    }
}

/// The playing item's picture, else the song's, else the station's logo.
struct NowPlayingArtwork: View {
    let station: Station
    @ObservedObject var player: AudioPlayer
    let side: CGFloat
    let cornerRadius: CGFloat
    /// The station's logo, not what plays (`StationArtwork.showsLogo`).
    var showsLogo = false

    var body: some View {
        Group {
            if station.kind == .playlist, !showsLogo,
               let thumb = player.currentPlaylistItem?.thumbnailUrl,
               let url = URL(string: thumb) {
                ArtworkImage(urls: [url])
                    .background(Theme.surfaceVariant)
            } else {
                // The picture the station's card asks for: from memory,
                // as the cards and the prefetch keep it.
                StationArtwork(
                    station: station,
                    cornerRadius: cornerRadius,
                    targetSize: CGSize(width: side, height: side),
                    requestWidth: HomeLayout.tilePictureWidth,
                    showsLogo: showsLogo
                )
            }
        }
        .frame(width: side, height: side)
        .clipShape(RoundedRectangle(cornerRadius: cornerRadius))
    }
}
