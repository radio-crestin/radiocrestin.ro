import SwiftUI

/// The video's subtitles, when its stream has some: a press opens the
/// choice of language, or none (`ChoiceSheet`). On the station page and
/// the full-screen player; the iPhone's remote offers the same ones
/// (`NowPlayingCenter`).
struct SubtitlesButton: View {
    @ObservedObject var subtitles: SubtitleSelection
    var size: CGFloat = CircleControl.side
    var isFocusable = true
    var onFocusChange: ((String, Bool) -> Void)? = nil

    @State private var isChoosing = false

    var body: some View {
        if !subtitles.options.isEmpty {
            CircleControl(
                icon: subtitles.selected == nil
                    ? "captions.bubble" : "captions.bubble.fill",
                tint: subtitles.selected == nil ? Theme.textPrimary : Theme.primary,
                isSelected: subtitles.selected != nil,
                label: "Subtitrări",
                isFocusable: isFocusable,
                size: size,
                onFocusChange: onFocusChange
            ) { isChoosing = true }
            .sheet(isPresented: $isChoosing) {
                ChoiceSheet(
                    title: "Subtitrări",
                    explanation: "Subtitrările acestui clip. Alegerea rămâne pentru următoarele.",
                    choices: [.init(value: SubtitleSelection.offID, label: "Dezactivate")]
                        + subtitles.options.map { .init(value: $0.id, label: $0.name) },
                    selection: Binding(
                        get: { subtitles.selected?.id ?? SubtitleSelection.offID },
                        set: { id in
                            subtitles.choose(subtitles.options.first { $0.id == id })
                        }
                    ),
                    onClose: { isChoosing = false }
                )
            }
        }
    }
}
