import Foundation

/// A favorite on its way along the "Favorite" row: the listener chose
/// "Mută" in the card's menu, and left and right now carry the card
/// among the others until a press leaves it there. As on tvOS's Home
/// Screen, where an app held down comes loose and moves with the remote.
///
/// The favorites stood in the order they were added in, with no way to
/// change it but to remove them and add them again.
struct FavoriteMove: Equatable {
    /// The station being moved.
    let stationId: Int
    /// The favorites as they stood when the move began: Back gives the
    /// move up and puts them back.
    let original: [String]
}
