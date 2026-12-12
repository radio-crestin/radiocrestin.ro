import AVFoundation
import SwiftUI
import UIKit

/// A bare video surface backed by an `AVPlayerLayer` bound to the shared
/// `AVPlayer`. We deliberately avoid `AVKit`'s `VideoPlayer` /
/// `AVPlayerViewController` so tvOS doesn't draw its own transport controls
/// on top — `NowPlayingView` renders a custom, brand-styled overlay instead.
///
/// `videoGravity` is `.resizeAspect` so 16:9 (or any) content is letter-/
/// pillar-boxed rather than cropped — nothing important gets cut off on a
/// 10-foot screen.
struct VideoSurfaceView: UIViewRepresentable {
    let player: AVPlayer
    /// Told whether the layer has a frame to show (`isReadyForDisplay`):
    /// until then it is black.
    var onReadyForDisplay: ((Bool) -> Void)? = nil

    func makeUIView(context: Context) -> PlayerLayerView {
        let view = PlayerLayerView()
        view.playerLayer.player = player
        view.playerLayer.videoGravity = .resizeAspect
        view.backgroundColor = .black
        view.onReadyForDisplay = onReadyForDisplay
        return view
    }

    func updateUIView(_ uiView: PlayerLayerView, context: Context) {
        // Re-bind only when the player instance actually changes to avoid
        // interrupting playback on every SwiftUI update pass.
        if uiView.playerLayer.player !== player {
            uiView.playerLayer.player = player
        }
        uiView.onReadyForDisplay = onReadyForDisplay
    }

    /// UIView whose backing layer *is* the `AVPlayerLayer`, so it resizes
    /// with the view automatically (no manual frame bookkeeping).
    final class PlayerLayerView: UIView {
        override static var layerClass: AnyClass { AVPlayerLayer.self }
        // swiftlint:disable:next force_cast
        var playerLayer: AVPlayerLayer { layer as! AVPlayerLayer }

        var onReadyForDisplay: ((Bool) -> Void)? {
            didSet { followReadiness() }
        }
        private var readiness: NSKeyValueObservation?

        private func followReadiness() {
            guard readiness == nil, onReadyForDisplay != nil else { return }
            readiness = playerLayer.observe(\.isReadyForDisplay, options: [.initial, .new]) { [weak self] layer, _ in
                let ready = layer.isReadyForDisplay
                DispatchQueue.main.async { self?.onReadyForDisplay?(ready) }
            }
        }
    }
}
