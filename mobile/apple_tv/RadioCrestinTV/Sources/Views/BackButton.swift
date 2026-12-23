import SwiftUI

/// Apple TV's own back button: the system's bordered capsule, which lifts
/// and lights in focus as the round buttons (`CircleControl`) do.
struct BackButton: View {
    var title = "Înapoi"
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Label(title, systemImage: "chevron.left")
                .font(.system(size: 26, weight: .semibold))
                .padding(.horizontal, 6)
        }
        .circleButtonStyle()
        .buttonBorderShape(.capsule)
    }
}

/// A modal's way out, as Apple TV's own alerts and sheets end: "Gata"
/// in the system's button, besides the remote's Back.
struct DoneButton: View {
    /// Across the sheet, as the buttons of a tvOS alert; else a capsule
    /// beside the modal's other buttons.
    var fillsWidth = false
    /// The modal has nothing else to focus (a QR code to scan): it takes
    /// the focus at once, over a screen whose control kept it.
    var isOnlyControl = false
    /// "Închide" where nothing is done in the modal, only looked at (the
    /// QR code of a song on YouTube).
    var title = "Gata"
    let action: () -> Void

    @FocusState private var isFocused: Bool

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.system(size: 28, weight: .semibold))
                .frame(maxWidth: fillsWidth ? .infinity : nil)
                .padding(.horizontal, fillsWidth ? 0 : Theme.Spacing.lg)
        }
        .buttonStyle(.bordered)
        .buttonBorderShape(fillsWidth ? .roundedRectangle(radius: 16) : .capsule)
        .focused($isFocused)
        .task {
            guard isOnlyControl else { return }
            try? await Task.sleep(for: .milliseconds(50))
            isFocused = true
        }
    }
}
