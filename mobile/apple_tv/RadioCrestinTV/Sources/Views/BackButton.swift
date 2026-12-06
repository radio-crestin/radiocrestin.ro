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
        .buttonStyle(.bordered)
        .buttonBorderShape(.capsule)
    }
}
