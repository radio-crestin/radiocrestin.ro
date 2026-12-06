import SwiftUI

/// One line of text that, when too long for its room, shows its end now
/// and then: soon after it appears it slides along to its last word,
/// rests, slides back, and waits `pause` before the next pass. Short text stays
/// still. Its height is the line's, whatever the text: nothing moves
/// around it.
struct MarqueeText: View {
    let text: String
    let font: Font
    /// Before the first pass: a moment to take in the start.
    var startDelay: Duration = .seconds(1)
    var pause: Duration = .seconds(15)

    @State private var textWidth: CGFloat = 0
    @State private var roomWidth: CGFloat = 0
    @State private var offset: CGFloat = 0

    /// Points a second: slow enough to read while it moves.
    private static let speed: CGFloat = 60

    private struct Pass: Equatable {
        let text: String
        let overflow: CGFloat
    }

    var body: some View {
        Text(text)
            .font(font)
            .lineLimit(1)
            .fixedSize()
            .onGeometryChange(for: CGFloat.self, of: \.size.width) { textWidth = $0 }
            .offset(x: offset)
            // A zero minimum: without one, the frame grew to the text's
            // width and the text never seemed too long.
            .frame(minWidth: 0, maxWidth: .infinity, alignment: .leading)
            .onGeometryChange(for: CGFloat.self, of: \.size.width) { roomWidth = $0 }
            .clipped()
            .accessibilityLabel(text)
            .task(id: Pass(text: text, overflow: textWidth - roomWidth)) {
                await slide(by: textWidth - roomWidth)
            }
    }

    private func slide(by overflow: CGFloat) async {
        offset = 0
        guard overflow > 1 else { return }
        let duration = Double(overflow / Self.speed)
        try? await Task.sleep(for: startDelay)
        while !Task.isCancelled {
            withAnimation(.linear(duration: duration)) { offset = -overflow }
            try? await Task.sleep(for: .seconds(duration + 2))
            guard !Task.isCancelled else { return }
            withAnimation(.easeInOut(duration: 0.6)) { offset = 0 }
            try? await Task.sleep(for: pause)
        }
    }
}
