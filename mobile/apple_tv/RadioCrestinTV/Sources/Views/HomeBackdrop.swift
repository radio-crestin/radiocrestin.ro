import SwiftUI

/// What the home screen's page lies on: charcoal that darkens downwards,
/// as behind tvOS's own Home Screen in the dark appearance. It stands
/// still while the rows scroll over it.
///
/// The page lay on the app's flat near-black (`Theme.background`) at
/// first. Nothing shows a shadow on black: the cards read as stuck on
/// the screen, where tvOS has them float over it (see `CardShadow`).
struct HomeBackdrop: View {
    var body: some View {
        LinearGradient(
            colors: [Self.top, Self.bottom],
            startPoint: .top, endPoint: .bottom
        )
    }

    /// #24262B. No lighter: under a station without focus, the song
    /// (`Theme.cardSubtitle`, white at 50%) renders #929395 on it, 4.9:1
    /// (computed), over WCAG AA's 4.5:1 for normal text.
    private static let top = Color(red: 0.14, green: 0.15, blue: 0.17)
    /// #0E0E11.
    private static let bottom = Color(red: 0.055, green: 0.055, blue: 0.065)
}
