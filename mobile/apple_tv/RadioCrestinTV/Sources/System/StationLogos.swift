import Combine
import Foundation

/// Keeps every station's logo in memory, at the size the hero and the cards
/// ask for it, so that any station picked shows its logo in the frame of the
/// press, not only the stations before and after it (the user: "preload all
/// the station thumbnails and display it until the song thumbnail is
/// loaded, the goal is to make it very fast").
///
/// The logos load a little after the catalog does, so the pictures of the
/// first screen go first, at a low priority and a few at a time
/// (`ArtworkLoader.preload(logos:)`). The catalog's logos are looked at again
/// when it changes; those already in memory are not loaded again.
@MainActor
final class StationLogos {
    static let shared = StationLogos()

    /// After the catalog loads or changes, before the logos load.
    static let delay: Duration = .seconds(2)

    private var catalogWatch: AnyCancellable?
    private var preloading: Task<Void, Never>?

    /// Preloads the logos of `appState`'s stations for a screen of `scale`,
    /// now and whenever they change.
    func follow(_ appState: AppState, scale: CGFloat) {
        catalogWatch = appState.$stations
            // Every merge of a song republishes the stations: their logos
            // are compared, cheaply, before anything is worked out.
            .removeDuplicates { $0.map(\.thumbnailUrl) == $1.map(\.thumbnailUrl) }
            .sink { [weak self] stations in
                self?.preload(stations, scale: scale)
            }
    }

    private func preload(_ stations: [Station], scale: CGFloat) {
        preloading?.cancel()
        let urls = stations.compactMap { StationArtwork.logoURL(for: $0, scale: scale) }
        guard !urls.isEmpty else { return }
        preloading = Task(priority: .utility) {
            try? await Task.sleep(for: Self.delay)
            guard !Task.isCancelled else { return }
            await ArtworkLoader.shared.preload(logos: urls)
        }
    }
}
