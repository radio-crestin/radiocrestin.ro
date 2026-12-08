import SwiftUI

/// A change of station shows as a cut: the next frame shows the new
/// station whole, its picture, lines, buttons and backdrop, with no fade or
/// slide from the last one (the user: "when i press next, you can even hide
/// the fade animation and use a cut, so that the feeling is instant").
/// Fades stay where the station stays: focus, a new song, the screensaver.
enum StationChange {
    /// Runs `change`, the state changes that pick another station, in a
    /// transaction that no view animates: `.animation(_:value:)` adds none
    /// to it, and transitions run without one.
    static func cut<Result>(_ change: () throws -> Result) rethrows -> Result {
        try withTransaction(transaction, change)
    }

    /// The transaction of a cut.
    static var transaction: Transaction {
        var transaction = Transaction()
        transaction.disablesAnimations = true
        return transaction
    }
}

extension View {
    /// The update in which `station` changes is a cut in this view, whatever
    /// the transaction it came in: for a view that may show a new station in
    /// an update that started elsewhere, as the list shown again under a
    /// station page closing.
    func cutsOnStationChange(_ station: Int?) -> some View {
        transaction(value: station) { transaction in
            transaction.animation = nil
            transaction.disablesAnimations = true
        }
    }
}
