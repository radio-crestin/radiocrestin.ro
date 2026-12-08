import SwiftUI

/// What plays, first on the list, above its rows (the user: "integrate
/// what's playing now above for you, aligned to left and that's easy to
/// focus and tap on it.. and also display its metadata and so on
/// nicely"): the song's picture, "Se aude acum", the song, its artist and
/// the station. A press opens the station's page, play in focus.
struct NowPlayingRow: View {
    let station: Station
    @ObservedObject var player: AudioPlayer
    let action: () -> Void

    private static let side = HomeLayout.nowPlayingSide
    private static let inset = HomeLayout.nowPlayingInset
    private static let textWidth: CGFloat = 760

    var body: some View {
        let title = NowPlayingLines.title(station, player: player)
        let artist = NowPlayingLines.artist(station)
        Button(action: action) {
            HStack(spacing: 28) {
                NowPlayingArtwork(station: station, player: player, side: Self.side,
                                  cornerRadius: 14)
                VStack(alignment: .leading, spacing: 6) {
                    HStack(spacing: 10) {
                        PlayingBars(isPlaying: player.wantsToPlay, height: 16)
                        Text(player.wantsToPlay ? "SE AUDE ACUM" : "ÎN PAUZĂ")
                            .font(.system(size: 17, weight: .bold))
                            .tracking(2)
                            .foregroundStyle(Theme.primaryBright)
                    }
                    MarqueeText(text: title, font: .system(size: 34, weight: .heavy))
                        .foregroundStyle(.white)
                    if !artist.isEmpty {
                        Text(artist)
                            .font(.system(size: 24))
                            .foregroundStyle(Theme.textSecondary)
                            .lineLimit(1)
                    }
                    StationInfoLine(station: station, size: 17, showsRating: false)
                }
                .frame(width: Self.textWidth, alignment: .leading)
                .id(title + artist)
                .transition(.opacity)
            }
            .padding(Self.inset)
            .animation(.easeInOut(duration: 0.4), value: title + artist)
        }
        .buttonStyle(.card)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(accessibilityText(title: title, artist: artist))
        .accessibilityAddTraits(.isButton)
    }

    private func accessibilityText(title: String, artist: String) -> String {
        let song = artist.isEmpty ? title : "\(title), \(artist)"
        return "Se aude acum: \(song), pe \(station.title)"
    }
}

/// What the now-playing blocks say: the song (a playlist's item), else the
/// station's name; and the song's artist.
enum NowPlayingLines {
    @MainActor
    static func title(_ station: Station, player: AudioPlayer) -> String {
        if station.kind == .playlist, let item = player.currentPlaylistItem {
            return item.title
        }
        return station.songTitle.isEmpty ? station.title : station.songTitle
    }

    static func artist(_ station: Station) -> String {
        station.kind == .playlist ? "" : station.songArtist
    }
}

/// The playing item's picture, else the song's, else the station's logo.
struct NowPlayingArtwork: View {
    let station: Station
    @ObservedObject var player: AudioPlayer
    let side: CGFloat
    let cornerRadius: CGFloat

    var body: some View {
        Group {
            if station.kind == .playlist,
               let thumb = player.currentPlaylistItem?.thumbnailUrl,
               let url = URL(string: thumb) {
                ArtworkImage(urls: [url])
                    .background(Theme.surfaceVariant)
            } else {
                StationArtwork(
                    station: station,
                    cornerRadius: cornerRadius,
                    targetSize: CGSize(width: side, height: side)
                )
            }
        }
        .frame(width: side, height: side)
        .clipShape(RoundedRectangle(cornerRadius: cornerRadius))
    }
}
