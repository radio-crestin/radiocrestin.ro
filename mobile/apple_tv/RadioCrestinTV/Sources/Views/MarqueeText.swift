import SwiftUI

/// One line of text that, when too long for its room, shows its end now
/// and then: soon after it appears it slides along to its last word,
/// rests, slides back, and waits `pause` before the next pass. Short text stays
/// still. Its height is the line's, whatever the text: nothing moves
/// around it.
///
/// Between passes a long line is cut at its room's edge, or, with
/// `truncatesAtRest`, ends in "…" there, which turns into the rest of the
/// line as a pass starts.
struct MarqueeText: View {
    let text: String
    let font: Font
    /// Before the first pass: a moment to take in the start.
    var startDelay: Duration = .seconds(1)
    var pause: Duration = .seconds(15)
    /// "…" at the room's edge between passes, rather than a cut letter.
    var truncatesAtRest = false

    @State private var textWidth: CGFloat = 0
    @State private var roomWidth: CGFloat = 0
    @State private var offset: CGFloat = 0
    /// A pass runs: the whole line shows, sliding.
    @State private var isPassing = false

    private struct Pass: Equatable {
        let text: String
        let overflow: CGFloat?
    }

    var body: some View {
        ZStack(alignment: .leading) {
            sliding
                .opacity(showsTruncated ? 0 : 1)
            if truncatesAtRest {
                Text(text)
                    .font(font)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .frame(minWidth: 0, maxWidth: .infinity, alignment: .leading)
                    .opacity(showsTruncated ? 1 : 0)
                    .accessibilityHidden(true)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(text)
        .task(id: Pass(text: text, overflow: overflow)) {
            await slide(by: overflow)
        }
    }

    /// The whole line, measured, moved by `offset` within its room.
    private var sliding: some View {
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
    }

    private var overflow: CGFloat? {
        MarqueeFit.overflow(text: textWidth, room: roomWidth)
    }

    private var showsTruncated: Bool {
        MarqueeFit.showsTruncated(truncatesAtRest: truncatesAtRest,
                                  overflow: overflow, isPassing: isPassing)
    }

    private func slide(by overflow: CGFloat?) async {
        offset = 0
        isPassing = false
        guard let overflow else { return }
        let duration = MarqueeFit.slideDuration(for: overflow)
        try? await Task.sleep(for: startDelay)
        while !Task.isCancelled {
            // The "…" gives way to the rest of the line, then it slides.
            withAnimation(.easeInOut(duration: MarqueeFit.ellipsisFade)) { isPassing = true }
            try? await Task.sleep(for: .seconds(MarqueeFit.ellipsisFade))
            guard !Task.isCancelled else { return }
            withAnimation(.linear(duration: duration)) { offset = -overflow }
            try? await Task.sleep(for: .seconds(duration + 2))
            guard !Task.isCancelled else { return }
            withAnimation(.easeInOut(duration: 0.6)) { offset = 0 }
            try? await Task.sleep(for: .seconds(0.6))
            guard !Task.isCancelled else { return }
            withAnimation(.easeInOut(duration: MarqueeFit.ellipsisFade)) { isPassing = false }
            try? await Task.sleep(for: pause)
        }
    }
}

/// Whether a marquee line fits its room, what it shows between passes,
/// and how long a pass takes (`MarqueeText`).
enum MarqueeFit {
    /// Points a second: slow enough to read while it moves.
    static let speed: CGFloat = 60
    /// The "…" fading into the rest of the line, and back.
    static let ellipsisFade: Double = 0.25

    /// How far the line runs past its room; nil when it fits (with a
    /// point of slack for rounding) or before the room is measured.
    static func overflow(text: CGFloat, room: CGFloat) -> CGFloat? {
        guard room > 0 else { return nil }
        let overflow = text - room
        return overflow > 1 ? overflow : nil
    }

    /// Whether the line shows cut with "…": too long, asked to, and
    /// between passes.
    static func showsTruncated(truncatesAtRest: Bool, overflow: CGFloat?, isPassing: Bool) -> Bool {
        truncatesAtRest && overflow != nil && !isPassing
    }

    /// Seconds a pass takes to slide by `overflow`.
    static func slideDuration(for overflow: CGFloat) -> Double {
        Double(max(0, overflow) / speed)
    }
}
