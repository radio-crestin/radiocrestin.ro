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

/// After previous / next, the playing screen's band leads with the new
/// station for a few seconds, as a TV names the channel it changed to: its
/// logo for the picture, its name the largest line, its row and place over
/// it, the song under it (`AmbientNowPlaying`). Then the song leads again,
/// in place. The user chose it to see the station playing "much easier …
/// especially when switching channels".
@MainActor
final class StationAnnouncement: ObservableObject {
    static let shared = StationAnnouncement()

    /// How long the band leads with the station after the last press: a
    /// TV's channel banner stays about as long; longer, it is in the way.
    static let duration: Duration = .seconds(3)
    /// The song taking the lead back.
    static let handOver = Animation.easeInOut(duration: 0.4)

    /// The station the band leads with; nil once the song leads again.
    @Published private(set) var stationId: Int?

    private var ending: Task<Void, Never>?

    /// Leads with `stationId` from the frame it is tuned in, a cut as the
    /// station change is (`StationChange`), until `duration` after the last
    /// press of a run.
    func announce(_ stationId: Int, for duration: Duration = duration) {
        StationChange.cut { self.stationId = stationId }
        ending?.cancel()
        ending = Task { [weak self] in
            try? await Task.sleep(for: duration)
            guard !Task.isCancelled else { return }
            withAnimation(Self.handOver) { self?.stationId = nil }
        }
    }
}
