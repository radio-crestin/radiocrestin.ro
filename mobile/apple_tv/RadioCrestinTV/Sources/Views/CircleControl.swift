import SwiftUI

/// A round button in Apple TV's own style: the system's bordered button
/// with a circle shape, so the focus looks and moves as in Apple's apps
/// (it lifts, turns light and follows the thumb on the remote). The play
/// button is the prominent one, in the brand's pink, and doubles up as
/// pause when `systemPause` is true, so the focused button stays the same
/// across the state.
///
/// `onFocusChange` is fired with the supplied `label` on focus gain and
/// loss so the parent can show the name of the focused button.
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
    /// False takes the control out of the focus's reach: the home
    /// screen's buttons while its page is scrolled (see `HomeChrome`).
    var isFocusable: Bool = true
    /// Its diameter: `side`, larger for a main play button, smaller for
    /// secondary ones.
    var size: CGFloat = CircleControl.side
    /// A spinner in place of the symbol: the play button while the audio
    /// connects.
    var isLoading: Bool = false
    var onFocusChange: ((_ label: String, _ isFocused: Bool) -> Void)? = nil
    let action: () -> Void

    @FocusState private var isFocused: Bool

    static let side: CGFloat = 80
    /// Between two of them: the focused one lifts and grows, and must
    /// show whole beside its neighbours.
    static let gap: CGFloat = 26

    var body: some View {
        styled(
            Button(action: action) {
                ZStack {
                    Image(systemName: systemPause ? "pause.fill" : icon)
                        .font(.system(size: size * 0.375, weight: .bold))
                        .foregroundStyle(symbolColor)
                        .opacity(isLoading ? 0 : 1)
                    ProgressView()
                        .tint(symbolColor)
                        .opacity(isLoading ? 1 : 0)
                }
                .frame(width: size * 0.65, height: size * 0.65)
                .animation(.easeInOut(duration: 0.15), value: isLoading)
            }
        )
        .buttonBorderShape(.circle)
        .frame(width: size, height: size)
        // Not `focusable(_:)`: around a button it made a second focus
        // target, which took the focus without the button's own effect.
        .disabled(!isFocusable)
        .focused($isFocused)
        // Named like its tooltip for VoiceOver: the symbol inside read
        // as an English image ("Back", "Pause", "Love").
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

    /// The brand's pink play button; the system's gray for the others.
    @ViewBuilder
    private func styled(_ button: some View) -> some View {
        button.circleButtonStyle(isPrimary: isPrimary)
    }

    /// A pink symbol (the favorite, a liked song) stays pink; the others
    /// take the system's colors, dark on the light focus.
    private var symbolColor: AnyShapeStyle {
        // The play button's white symbol vanished on the light focus.
        if isPrimary { return AnyShapeStyle(isFocused ? Theme.primary : .white) }
        if tint != Theme.textPrimary { return AnyShapeStyle(tint) }
        return AnyShapeStyle(.primary)
    }
}

extension View {
    /// Apple TV's own round button: Liquid Glass from tvOS 26 (the play
    /// button's tinted pink), the system's bordered button before.
    @ViewBuilder
    func circleButtonStyle(isPrimary: Bool = false) -> some View {
        if #available(tvOS 26.0, *) {
            if isPrimary {
                buttonStyle(.glassProminent).tint(Theme.primary)
            } else {
                buttonStyle(.glass)
            }
        } else if isPrimary {
            buttonStyle(.borderedProminent).tint(Theme.primary)
        } else {
            buttonStyle(.bordered)
        }
    }
}
