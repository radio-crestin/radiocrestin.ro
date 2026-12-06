import Foundation

/// The moods (`Song.categories`) of the song the listener hears, which the
/// background pictures follow (`BackgroundGallery`).
///
/// `AppState` sets it whenever its current station changes: that station's
/// song is the one heard, merged at the audio's place on the timeline
/// (`heardClock`), not the live one minutes ahead of a buffered listener.
@MainActor
final class HeardSongCategories {
    static let shared = HeardSongCategories()

    private(set) var categories: Set<String> = []

    func update(from station: Station?) {
        categories = Set(station?.songCategories ?? [])
    }
}
