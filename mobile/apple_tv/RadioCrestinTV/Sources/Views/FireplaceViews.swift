import AVFoundation
import SwiftUI

/// The fire's video over the landscape picture behind a screen, while the
/// fireplace burns (`Fireplace.isShowing`); it fades in and out over the
/// picture when the fire is lit or put out.
struct FireplaceBackdrop: View {
    /// The black laid over the fire, for the text over it.
    var dim: Double = 0
    /// Fades in as the fire is lit. Off where the fire comes with a screen
    /// that fades in itself (the resting screen): faded on its own as
    /// well, what lay under it showed through.
    var fadesIn = true

    @ObservedObject private var fireplace = Fireplace.shared

    var body: some View {
        ZStack {
            if fireplace.isShowing, let player = fireplace.videoPlayer {
                LoopingVideoSurface(player: player)
                    .fireFramed()
                    .overlay(Color.black.opacity(dim))
                    .transition(fadesIn ? .opacity : .identity)
            }
        }
        .animation(.easeInOut(duration: 0.8), value: fireplace.isShowing)
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// The fire in the middle of the screen: its flames and embers stand a
/// little high in the video, so it comes down by a twentieth of the
/// screen's height, and grows just enough that its top edge stays out of
/// sight (the user: "align semineu video to be a bit lower.. so that it's
/// perfectly aligned in the center").
enum FireFraming {
    /// How far down, as a share of the screen's height.
    static let drop: CGFloat = 0.05
    /// Twice the drop more: the top stays covered.
    static let scale: CGFloat = 1 + 2 * drop
}

private extension View {
    func fireFramed() -> some View {
        scaleEffect(FireFraming.scale)
            .offset(y: FireFraming.drop * AmbientLayout.screenHeight)
            .clipped()
    }
}

/// A muted loop filling the screen: cropped, not letterboxed, as the
/// pictures it replaces.
private struct LoopingVideoSurface: UIViewRepresentable {
    let player: AVPlayer

    func makeUIView(context: Context) -> VideoSurfaceView.PlayerLayerView {
        let view = VideoSurfaceView.PlayerLayerView()
        view.playerLayer.player = player
        view.playerLayer.videoGravity = .resizeAspectFill
        view.backgroundColor = .clear
        return view
    }

    func updateUIView(_ view: VideoSurfaceView.PlayerLayerView, context: Context) {
        if view.playerLayer.player !== player { view.playerLayer.player = player }
    }
}

/// The resting screen's credit: the picture's photographer, or the fire's
/// videographer while the fire shows.
struct BackdropCredit: View {
    let picture: BackgroundGallery.Picture?

    @ObservedObject private var fireplace = Fireplace.shared
    @ObservedObject private var videos = Fireplace.shared.videos

    var body: some View {
        if fireplace.isShowing {
            if let video = videos.shown, let author = video.author, !author.isEmpty {
                Text(["Video: \(author)", video.sourceName].compactMap { $0 }.joined(separator: " · "))
                    .font(.system(size: 16, weight: .medium))
                    .foregroundStyle(.white.opacity(0.6))
                    .shadow(color: .black.opacity(0.5), radius: 6)
                    .transition(.opacity)
            }
        } else {
            PictureCredit(picture: picture)
        }
    }
}

extension BackgroundVideoStore.FilesState {
    var isDownloading: Bool {
        if case .downloading = self { return true }
        return false
    }

    /// The fire shows: from its copy here, or from its stream while the
    /// copy downloads.
    var showsFire: Bool {
        switch self {
        case .ready, .streaming: true
        case .idle, .downloading, .failed: false
        }
    }
}
