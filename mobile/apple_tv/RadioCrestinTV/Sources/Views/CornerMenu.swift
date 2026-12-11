import SwiftUI

/// The menu that opens under Settings in the top right corner while the
/// focus is on Settings or in the menu (the user: "melodii recente,
/// distribuie, semineu, somn should be moved in an automatically opened
/// menu when going to settings"). A glass platter that grows out of the
/// button with the system's spring, as tvOS's own menus do; its rows light
/// up white under the focus.
struct CornerMenuPanel<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 4) { content }
            // Room for the focused row's lift inside the platter.
            .padding(16)
            .frame(width: CornerMenuLayout.width)
            .menuPlatter()
            .shadow(color: .black.opacity(0.35), radius: 30, y: 14)
    }
}

enum CornerMenuLayout {
    static let width: CGFloat = 540
    /// From the buttons' line to the menu: close under them (the user:
    /// "make it a bit closer to the buttons"). The focus goes past
    /// Settings to the first row, so no name shows under it.
    static let gap: CGFloat = 22
}

extension AnyTransition {
    /// Out of the button under it: grows from its bottom left corner and
    /// fades in; shrinks back into it.
    static var menuAbove: AnyTransition {
        .asymmetric(
            insertion: .scale(scale: 0.6, anchor: .bottomLeading).combined(with: .opacity),
            removal: .scale(scale: 0.85, anchor: .bottomLeading).combined(with: .opacity)
        )
    }

    /// Out of the button above it: grows from its top right corner and
    /// fades in; shrinks back into it.
    static var cornerMenu: AnyTransition {
        .asymmetric(
            insertion: .scale(scale: 0.6, anchor: .topTrailing).combined(with: .opacity),
            removal: .scale(scale: 0.85, anchor: .topTrailing).combined(with: .opacity)
        )
    }
}

extension Animation {
    /// The system menus' quick spring.
    static var cornerMenu: Animation { .spring(response: 0.32, dampingFraction: 0.86) }
}

private extension View {
    /// Clear Liquid Glass from tvOS 26 (the system's thinnest material
    /// before): what is behind shows through (the user: "the background
    /// easier to see"), over a light dim that keeps the rows legible, as
    /// Apple asks of clear glass, and a fine light edge that draws the
    /// platter on a dark picture.
    @ViewBuilder
    func menuPlatter() -> some View {
        let shape = RoundedRectangle(cornerRadius: 30, style: .continuous)
        Group {
            if #available(tvOS 26.0, *) {
                glassEffect(.clear, in: shape)
            } else {
                background(.ultraThinMaterial, in: shape)
            }
        }
        .background(Color.black.opacity(0.22), in: shape)
        .overlay(shape.strokeBorder(Color.white.opacity(0.22), lineWidth: 1.5))
    }
}

/// A row of the menu: a symbol, a name, and on the right what it is set
/// to (the sleep timer's end, the fire's download).
struct CornerMenuRowLabel: View {
    let icon: String
    let title: String
    var detail: String? = nil
    var isLoading = false
    /// Pink while what it turns on is on (the fire, the sleep timer).
    var isOn = false

    var body: some View {
        HStack(spacing: 18) {
            ZStack {
                if isLoading {
                    ProgressView().scaleEffect(0.7)
                } else {
                    Image(systemName: icon)
                        .font(.system(size: 26, weight: .semibold))
                }
            }
            .frame(width: 36)
            Text(title)
                .font(.system(size: 26, weight: .semibold))
                .lineLimit(1)
            Spacer(minLength: 12)
            if let detail {
                Text(detail)
                    .font(.system(size: 22, weight: .medium))
                    .lineLimit(1)
                    .opacity(0.7)
            }
        }
        .modifier(OnTint(isOn: isOn))
    }

    /// The symbol and name pink while on, as the corner's buttons were;
    /// dark on the focus's white, which pink would not read on.
    private struct OnTint: ViewModifier {
        let isOn: Bool
        @Environment(\.isFocused) private var isFocused

        func body(content: Content) -> some View {
            content.foregroundStyle(isOn && !isFocused ? Theme.primary : Color.primary)
        }
    }
}

/// The rows' look: clear at rest, a white rounded row under the focus,
/// with the text turned dark, lifted a little, as in the system's menus.
struct CornerMenuRowStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        Row(configuration: configuration)
    }

    private struct Row: View {
        let configuration: Configuration
        @Environment(\.isFocused) private var isFocused

        var body: some View {
            configuration.label
                .environment(\.colorScheme, isFocused ? .light : .dark)
                .padding(.horizontal, 22)
                .frame(height: 68)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background {
                    RoundedRectangle(cornerRadius: 18, style: .continuous)
                        .fill(.white)
                        .opacity(isFocused ? 1 : 0)
                        .shadow(color: .black.opacity(isFocused ? 0.25 : 0), radius: 12, y: 6)
                }
                .scaleEffect(configuration.isPressed ? 0.98 : (isFocused ? 1.02 : 1))
                .animation(.snappy(duration: 0.18), value: isFocused)
                .animation(.snappy(duration: 0.12), value: configuration.isPressed)
        }
    }
}

/// A row that does one thing on a press.
struct CornerMenuRow: View {
    let icon: String
    let title: String
    var detail: String? = nil
    var isLoading = false
    var isOn = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            CornerMenuRowLabel(icon: icon, title: title, detail: detail,
                               isLoading: isLoading, isOn: isOn)
        }
        .buttonStyle(CornerMenuRowStyle())
        .accessibilityLabel(detail.map { "\(title), \($0)" } ?? title)
    }
}

/// "Pornește șemineul" / "Oprește șemineul" (the user: "make sure the label
/// is like porneste semineul, opreste semineul"); while the fire's files
/// download, how far along; once they failed, a press tries again.
struct FireplaceMenuRow: View {
    @ObservedObject var settings: FireplaceSettings
    @ObservedObject private var videos = Fireplace.shared.videos

    var body: some View {
        let isOn = settings.isOn
        let files = videos.files
        CornerMenuRow(
            icon: isOn && files != .failed ? "flame.fill" : "flame",
            title: Self.title(isOn: isOn, files: files),
            detail: Self.detail(isOn: isOn, files: files),
            isLoading: isOn && files.isDownloading,
            isOn: isOn && files.showsFire,
            action: press
        )
    }

    private func press() {
        if settings.isOn, videos.files == .failed {
            Fireplace.shared.retryDownload()
        } else {
            settings.toggle()
        }
    }

    /// What a press does.
    static func title(isOn: Bool, files: BackgroundVideoStore.FilesState) -> String {
        guard isOn else { return "Pornește șemineul" }
        return files == .failed ? "Reîncearcă șemineul" : "Oprește șemineul"
    }

    /// How the fire's files are, while it burns: downloading, failed. Its
    /// stream shows the fire meanwhile: the row is lit, as once they are
    /// here; Settings says how far its copy is.
    static func detail(isOn: Bool, files: BackgroundVideoStore.FilesState) -> String? {
        guard isOn else { return nil }
        switch files {
        case let .downloading(fraction): return "Se descarcă · \(Int((fraction * 100).rounded()))%"
        case .failed: return "Nu s-a descărcat"
        case .idle, .streaming, .ready: return nil
        }
    }
}

/// "Sunet șemineu", under the fire's row while it burns (the user: "the
/// firecracker sound can be configured by tapping on the quick setting of
/// semineu"): its levels in the system's own menu, the one set checked, as
/// Settings' row; on the right, the level now.
struct FireplaceSoundMenuRow: View {
    @ObservedObject var settings: FireplaceSettings

    var body: some View {
        Menu {
            ForEach(FireplaceSoundLevel.allCases) { level in
                Button {
                    settings.soundLevel = level
                } label: {
                    if settings.soundLevel == level {
                        Label(level.label, systemImage: "checkmark")
                    } else {
                        Text(level.label)
                    }
                }
            }
        } label: {
            CornerMenuRowLabel(
                icon: Self.icon(settings.soundLevel),
                title: "Sunet șemineu",
                detail: settings.soundLevel.label
            )
        }
        .menuStyle(.button)
        .buttonStyle(CornerMenuRowStyle())
        .accessibilityLabel("Sunet șemineu, \(settings.soundLevel.label)")
    }

    /// A crossed speaker while it is off, more waves as it gets louder.
    static func icon(_ level: FireplaceSoundLevel) -> String {
        switch level {
        case .off: "speaker.slash"
        case .quiet: "speaker.wave.1"
        case .medium: "speaker.wave.2"
        case .loud: "speaker.wave.3"
        }
    }
}

/// "Subtitrări", when the video has some (the user: "move the subtitles in
/// the quick settings"): its languages and "Dezactivate" in the system's
/// own menu, the one shown checked; on the right, the language shown. The
/// choice stays for the next videos (`SubtitleSelection`).
struct SubtitlesMenuRow: View {
    @ObservedObject var subtitles: SubtitleSelection

    var body: some View {
        Menu {
            choice(Self.offName, isChosen: subtitles.selected == nil) {
                subtitles.choose(nil)
            }
            ForEach(subtitles.options) { option in
                choice(option.name, isChosen: subtitles.selected == option) {
                    subtitles.choose(option)
                }
            }
        } label: {
            CornerMenuRowLabel(
                icon: subtitles.selected == nil ? "captions.bubble" : "captions.bubble.fill",
                title: "Subtitrări",
                detail: Self.detail(subtitles.selected?.name),
                isOn: subtitles.selected != nil
            )
        }
        .menuStyle(.button)
        .buttonStyle(CornerMenuRowStyle())
        .accessibilityLabel("Subtitrări, \(Self.detail(subtitles.selected?.name))")
    }

    private func choice(_ name: String, isChosen: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            if isChosen {
                Label(name, systemImage: "checkmark")
            } else {
                Text(name)
            }
        }
    }

    static let offName = "Dezactivate"

    /// The language shown, or "Dezactivate".
    static func detail(_ shownName: String?) -> String {
        shownName ?? offName
    }
}

/// "Somn", its delays in the system's own menu; on the right, when the
/// timer ends while it runs.
struct SleepMenuRow: View {
    @ObservedObject var nightModes: NightModes

    var body: some View {
        Menu {
            ForEach(NightModes.sleepChoices, id: \.self) { delay in
                Button {
                    nightModes.setSleep(after: delay)
                } label: {
                    if nightModes.sleepDelay == delay {
                        Label(DelayLabel.text(delay), systemImage: "checkmark")
                    } else {
                        Text(DelayLabel.text(delay))
                    }
                }
            }
        } label: {
            CornerMenuRowLabel(
                icon: nightModes.sleepsAt == nil ? "moon.zzz" : "moon.zzz.fill",
                title: "Somn",
                detail: Self.detail(nightModes),
                isOn: nightModes.sleepsAt != nil
            )
        }
        .menuStyle(.button)
        .buttonStyle(CornerMenuRowStyle())
        .accessibilityLabel(SleepTimerName.text(nightModes))
    }

    /// "Oprit", or "până la 23:10" while it runs.
    @MainActor
    static func detail(_ nightModes: NightModes) -> String {
        guard let sleepsAt = nightModes.sleepsAt else { return "Oprit" }
        return "până la \(sleepsAt.formatted(date: .omitted, time: .shortened))"
    }
}

/// The sleep timer's name for VoiceOver: "Somn", and when it ends.
@MainActor
enum SleepTimerName {
    static func text(_ nightModes: NightModes) -> String {
        guard let sleepsAt = nightModes.sleepsAt else { return "Somn" }
        return "Somn · până la \(sleepsAt.formatted(date: .omitted, time: .shortened))"
    }
}
