import AVFoundation
import Flutter
import UIKit

/// A view whose own layer is an `AVPlayerLayer` bound to the app's video
/// player (`NativeVideoPlayer`), as the Apple TV app draws its video: the
/// decoder's frames go straight to the screen, with no copy through
/// Flutter.
final class NativeVideoLayerView: UIView {
    override static var layerClass: AnyClass { AVPlayerLayer.self }
    // swiftlint:disable:next force_cast
    var playerLayer: AVPlayerLayer { layer as! AVPlayerLayer }

    /// Called when the layer has the current item's first frame.
    var onReadyForDisplay: (() -> Void)?
    private var readyObservation: NSKeyValueObservation?

    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .black
        // Letter- or pillar-boxed, never cropped, as in the Apple TV app.
        playerLayer.videoGravity = .resizeAspect
        readyObservation = playerLayer.observe(\.isReadyForDisplay, options: [.new]) {
            [weak self] layer, _ in
            guard layer.isReadyForDisplay else { return }
            DispatchQueue.main.async { self?.onReadyForDisplay?() }
        }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("init(coder:) is not used") }

    deinit {
        readyObservation?.invalidate()
    }
}

/// The platform view `flutter_airplay/video_view`: the picture of
/// `NativeVideoPlayer`, wherever Flutter places it.
final class NativeVideoPlatformView: NSObject, FlutterPlatformView {
    private let videoView = NativeVideoLayerView(frame: .zero)

    override init() {
        super.init()
        NativeVideoPlayer.shared?.attach(videoView)
    }

    deinit {
        // A picture no longer shown draws no more frames.
        videoView.playerLayer.player = nil
    }

    func view() -> UIView { videoView }
}

final class NativeVideoViewFactory: NSObject, FlutterPlatformViewFactory {
    func create(
        withFrame frame: CGRect,
        viewIdentifier viewId: Int64,
        arguments args: Any?
    ) -> FlutterPlatformView {
        NativeVideoPlatformView()
    }
}
