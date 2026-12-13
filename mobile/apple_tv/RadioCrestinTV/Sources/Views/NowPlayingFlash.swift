import SwiftUI

/// Over a video shown alone (the home screen resting on it, or the video
/// player with its controls hidden): when the station or the playlist's
/// item changes, by a TV remote's channel buttons or the phone's next,
/// what now plays shows for a few seconds, as a TV names the channel, then
/// fades away (the user: "the idea is to see what channel is playing"): its
/// lines as a resting radio station shows them, over a shade, no glass
/// ("display the thing like stations, and then hide it, without that
/// background of the control state"). A radio station's resting screen
/// names it all the time (`AmbientView`).
struct NowPlayingFlash: View {
    let station: Station?
    @ObservedObject var player: AudioPlayer
    /// When the channel changed before this showed: a new channel's video
    /// shows alone only once it plays, so it is named as it appears.
    var changedAt: Date? = nil
    /// The new channel still loads: the band stays, and its seconds count
    /// from when the video shows.
    var holds = false

    /// When the flash came up; nil while it is away.
    @State private var shownAt: Date?

    static let duration: Duration = .seconds(5)
    /// A video that took longer than this to start is not named late.
    static let latestNaming: TimeInterval = 20

    var body: some View {
        ZStack(alignment: .bottomLeading) {
            if let station, shownAt != nil || holds {
                legibilityShade
                AmbientNowPlaying(station: station, player: player)
                    .padding(.horizontal, AmbientLayout.sideInset)
                    .padding(.bottom, AmbientLayout.bottomInset)
                    .transition(.opacity)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .animation(.easeInOut(duration: 0.6), value: shownAt != nil || holds)
        .onChange(of: Playing(stationId: station?.id, item: player.playlistIndex)) { old, new in
            // Not when the screen first shows: only a change names it.
            guard old != new, new.stationId != nil else { return }
            shownAt = Date()
        }
        .onChange(of: holds) { held, holds in
            if held, !holds { shownAt = Date() }
        }
        .onAppear {
            guard let changedAt,
                  Date().timeIntervalSince(changedAt) < Self.latestNaming else { return }
            shownAt = Date()
        }
        .task(id: shownAt) {
            guard shownAt != nil else { return }
            try? await Task.sleep(for: Self.duration)
            guard !Task.isCancelled else { return }
            shownAt = nil
        }
    }

    /// What plays: another station, or another item of a playlist.
    private struct Playing: Equatable {
        let stationId: Int?
        let item: Int
    }

    /// Darker along the lower edge, so the names read over a bright video.
    private var legibilityShade: some View {
        LinearGradient(
            colors: [.clear, .black.opacity(0.75)],
            startPoint: .top, endPoint: .bottom
        )
        .frame(height: 480)
        .frame(maxHeight: .infinity, alignment: .bottom)
        .transition(.opacity)
        .accessibilityHidden(true)
    }
}
