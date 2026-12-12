import SwiftUI

/// Over a video shown alone (the home screen resting on it, or the video
/// player with its controls hidden): when the station or the playlist's
/// item changes, by a TV remote's channel buttons or the phone's next,
/// what now plays shows for a few seconds, as a TV names the channel, then
/// fades away: the playing screen's band on its glass, without its buttons
/// (the user: "display the media controls thing, but without the
/// controls.. the idea is to see what channel is playing"). A radio
/// station's resting screen names it all the time (`AmbientView`).
struct NowPlayingFlash: View {
    let station: Station?
    @ObservedObject var player: AudioPlayer
    /// When the channel changed before this showed: a new channel's video
    /// shows alone only once it plays, so it is named as it appears.
    var changedAt: Date? = nil

    /// When the flash came up; nil while it is away.
    @State private var shownAt: Date?

    static let duration: Duration = .seconds(5)
    /// A video that took longer than this to start is not named late.
    static let latestNaming: TimeInterval = 20

    var body: some View {
        ZStack(alignment: .bottomLeading) {
            if let station, shownAt != nil {
                band(station)
                    .padding(.horizontal, AmbientLayout.sideInset)
                    .padding(.bottom, AmbientLayout.bottomInset)
                    .transition(.opacity)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .animation(.easeInOut(duration: 0.6), value: shownAt)
        .onChange(of: Playing(stationId: station?.id, item: player.playlistIndex)) { old, new in
            // Not when the screen first shows: only a change names it.
            guard old != new, new.stationId != nil else { return }
            shownAt = Date()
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

    /// The band as the playing screen shows it, its glass in the same
    /// place, the lines beside the picture's middle.
    private func band(_ station: Station) -> some View {
        HStack(alignment: .bottom) {
            AmbientNowPlaying(station: station, player: player)
                .layoutPriority(1)
            Spacer(minLength: Theme.Spacing.xxl)
        }
        .background {
            GlassPane(cornerRadius: BandGlass.cornerRadius)
                .padding(BandGlass.overhang)
        }
    }
}
