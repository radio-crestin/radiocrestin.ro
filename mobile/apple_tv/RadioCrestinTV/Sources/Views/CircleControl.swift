import SwiftUI

/// Circular focusable control. The play button doubles up as pause when
/// `systemPause` is true — keeps the focused element stable across state.
///
/// We use `.buttonStyle(.plain)` instead of `.card` because the system
/// card style draws a rounded *rectangle* halo around what is visually a
/// circle, which looks like a sticker. With `.plain` we own the focus
/// treatment: scale up + brand-pink glow that follows the circular shape.
///
/// `onFocusChange` is fired with the supplied `label` on focus gain and
/// loss so the parent can render a tooltip-style status line below the
/// row.
///
/// Now Playing's controls, and the home screen's under its hero.
struct CircleControl: View {
    let icon: String
    var isPrimary: Bool = false
    var systemPause: Bool = false
    var tint: Color = Theme.textPrimary
    /// A toggle that is on (a liked song): VoiceOver says "selected", as
    /// the filled pink icon shows it. Its name stays what it does.
    var isSelected: Bool = false
    /// What the control does, in Romanian: its tooltip and its VoiceOver
    /// name.
    var label: String = ""
    /// False takes the control out of the focus's reach, without the
    /// dimming of `disabled`: the home screen's buttons while its page
    /// is scrolled (see `HomeChrome`).
    var isFocusable: Bool = true
    /// False leaves the control without a shadow while it rests: the
    /// home screen's buttons, where the shadow showed as a dark ring
    /// on the lit backdrop. The glow of the focused one stays.
    var restsOnShadow: Bool = true
    var onFocusChange: ((_ label: String, _ isFocused: Bool) -> Void)? = nil
    let action: () -> Void

    @FocusState private var isFocused: Bool

    static let side: CGFloat = 80

    private var fill: Color {
        if isFocused { return .white }
        return isPrimary ? Theme.primary : Theme.surfaceVariant
    }

    /// Dark on the white of the focus; a pink symbol (the favorite, the
    /// liked song) and the play button keep their pink.
    private var iconColor: Color {
        guard isFocused else { return isPrimary ? .white : tint }
        if isPrimary { return Theme.primary }
        return tint == Theme.textPrimary ? .black : tint
    }

    var body: some View {
        // We use a focusable view + tap gesture instead of `Button`
        // because tvOS draws a rounded-rectangle halo around any
        // `Button`, regardless of `buttonStyle`. By owning the focus
        // visual ourselves we get a circle that hugs the control
        // (matches Apple Music's playback chrome).
        ZStack {
            Circle().fill(fill)
            Image(systemName: systemPause ? "pause.fill" : icon)
                .font(.system(size: 33, weight: .bold))
                .foregroundStyle(iconColor)
        }
        .frame(width: Self.side, height: Self.side)
        // In focus, as Apple's own buttons: white, lifted, no border. A
        // scale, not a size: nothing around the button moves.
        .scaleEffect(isFocused ? 1.15 : 1.0)
        .shadow(
            color: isFocused
                ? (isPrimary
                    ? Theme.primary.opacity(0.55)
                    : .black.opacity(0.5))
                : .black.opacity(restsOnShadow ? 0.25 : 0),
            radius: isFocused ? 16 : 6,
            x: 0,
            y: isFocused ? 8 : 3
        )
        .animation(.spring(response: 0.28, dampingFraction: 0.72),
                   value: isFocused)
        .focusable(isFocusable)
        .focused($isFocused)
        // Siri-Remote Select fires onTapGesture on tvOS when the view
        // is focused — same activation contract as a Button.
        .onTapGesture(perform: action)
        // A button named like its tooltip for VoiceOver. Not being a
        // `Button`, it read the symbol inside as an English image
        // ("Back", "Pause", "Love").
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(label)
        .accessibilityAddTraits(
            isSelected ? [.isButton, .isSelected] : .isButton
        )
        .accessibilityAction(.default, action)
        .onChange(of: isFocused) { _, focused in
            onFocusChange?(label, focused)
        }
        // Play/pause and favorite swap their `label` string mid-focus
        // (Redă ↔ Pauză, Adaugă ↔ Elimină). Without this, the parent's
        // `focusedAction` stays pinned to the *old* label and the
        // tooltip below the button vanishes after the first state
        // flip. Re-publish on every label change while focused so the
        // descriptor follows the current action.
        .onChange(of: label) { _, newLabel in
            if isFocused { onFocusChange?(newLabel, true) }
        }
    }
}
