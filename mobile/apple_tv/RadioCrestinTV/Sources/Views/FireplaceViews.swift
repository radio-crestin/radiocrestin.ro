import AVFoundation
import SwiftUI

/// The fire's video over the landscape picture behind a screen, while the
/// fireplace burns (`Fireplace.isShowing`); it fades in and out over the
/// picture when the fire is lit or put out.
struct FireplaceBackdrop: View {
    /// The black laid over the fire, for the text over it.
    var dim: Double = 0

    @ObservedObject private var fireplace = Fireplace.shared

    var body: some View {
        ZStack {
            if fireplace.isShowing, let player = fireplace.videoPlayer {
                LoopingVideoSurface(player: player)
                    .overlay(Color.black.opacity(dim))
                    .transition(.opacity)
            }
        }
        .animation(.easeInOut(duration: 0.8), value: fireplace.isShowing)
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .accessibilityHidden(true)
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
            if let video = videos.fireplace, let author = video.author, !author.isEmpty {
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

/// The fireplace's button in the top right corner, two states: the fire
/// lit (a filled pink flame) or out. Shown once Settings' "Șemineu" is on.
struct FireplaceCornerButton<Control: Hashable>: View {
    @ObservedObject var settings: FireplaceSettings
    let isFocusable: Bool
    let focus: FocusState<Control?>.Binding
    let control: Control
    var onMove: ((MoveCommandDirection) -> Void)? = nil

    var body: some View {
        if settings.isAvailable {
            let isOn = settings.isOn
            CornerSlot(name: Self.name(isOn: isOn), isFocused: focus.wrappedValue == control) {
                CircleControl(
                    icon: isOn ? "flame.fill" : "flame",
                    tint: isOn ? Theme.primary : Theme.textPrimary,
                    isSelected: isOn,
                    label: Self.name(isOn: isOn),
                    isFocusable: isFocusable,
                    size: HomeLayout.cornerButtonSide,
                    action: settings.toggle
                )
                .focused(focus, equals: control)
                .onMoveCommand { onMove?($0) }
            }
            .transition(.opacity)
        }
    }

    /// What it says under it: what burns, or what a press does.
    static func name(isOn: Bool) -> String {
        isOn ? "Șemineu pornit" : "Pornește șemineul"
    }
}
