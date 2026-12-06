import SwiftUI

/// Settings, opened from the home screen's corner, in Apple TV's own
/// style: a list of rows, each with its value on the right; a press opens
/// that setting's choices on their own (`ChoiceSheet`), or a page as a QR
/// code to read on the phone (Apple TV has no browser to open URLs into).
struct SettingsView: View {
    /// How far behind live radio plays (`AppState.seekMode`). The page
    /// shows nothing else of the app's state, so it takes this binding
    /// instead of observing `AppState`: a metadata sync no longer redraws
    /// it under the listener's focus.
    @Binding var seekMode: SeekMode
    /// The idle mode's delays and the background pictures' pace.
    @ObservedObject var ambient: AmbientSettings
    /// Toggles playback on the Siri Remote's Play/Pause while a sheet is
    /// up: the page's own handler does not reach into a full-screen cover.
    /// The coordinator rather than a closure: the root would hand over a
    /// new closure on every render, and SwiftUI then redraws the page.
    let playback: PlaybackCoordinator
    let onBack: () -> Void

    @State private var openLink: LegalLink?
    @State private var showContact = false
    @State private var openChoice: Setting?

    /// A page opened as a QR code.
    private struct LegalLink: Identifiable {
        let id: String
        /// The QR sheet's title: the name of the row that opened it, since
        /// the sheet shows a page, not a station to share.
        let title: String
        let url: URL
    }

    /// A setting whose choices open on their own.
    private enum Setting: String, Identifiable {
        case seekMode, playerIdle, screensaver, pictures, verseDelay, verseBackground
        var id: String { rawValue }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            HStack(spacing: Theme.Spacing.lg) {
                BackButton(action: onBack)
                Text("Setări")
                    .font(.system(size: 48, weight: .heavy))
                    .foregroundStyle(Theme.textPrimary)
            }
            List {
                Section("Redare") {
                    valueRow("Încărcare în avans", icon: "clock.arrow.circlepath",
                             value: seekMode.label) { openChoice = .seekMode }
                }
                Section("Ecran de repaus") {
                    valueRow("În player", icon: "play.rectangle",
                             value: DelayLabel.text(ambient.playerIdleDelay)) {
                        openChoice = .playerIdle
                    }
                    valueRow("Pe ecranul principal", icon: "sparkles.tv",
                             value: DelayLabel.text(ambient.screensaverDelay)) {
                        openChoice = .screensaver
                    }
                    valueRow("Schimbă imaginea de fundal", icon: "photo.on.rectangle",
                             value: DelayLabel.text(ambient.pictureInterval)) {
                        openChoice = .pictures
                    }
                }
                Section("Versetul zilei") {
                    valueRow("Arată versetul", icon: "book",
                             value: DelayLabel.text(ambient.verseDelay)) {
                        openChoice = .verseDelay
                    }
                    valueRow("Fundal", icon: "photo",
                             value: ambient.verseBackground.label) {
                        openChoice = .verseBackground
                    }
                }
                Section("Contact") {
                    valueRow("Scrie-ne pe WhatsApp", icon: "message.fill",
                             value: "Cod QR", action: openContact)
                }
                Section("Legal") {
                    valueRow("Termeni și condiții", icon: "doc.text",
                             value: "Cod QR", action: openTerms)
                    valueRow("Politica de confidențialitate", icon: "lock.shield",
                             value: "Cod QR", action: openPrivacy)
                    valueRow("Site web", icon: "globe",
                             value: "radiocrestin.ro", action: openWebsite)
                }
                Section("Despre aplicație") {
                    // A row like the others, so the focus reaches the end
                    // of the list; it does nothing.
                    valueRow("Versiune", icon: "info.circle",
                             value: appVersionString, action: {})
                }
            }
        }
        .padding(.horizontal, Theme.Spacing.xxl)
        .padding(.top, Theme.Spacing.xl)
        .sheet(item: $openChoice) { setting in
            choiceSheet(for: setting)
                .onPlayPauseCommand { playback.togglePlayback() }
        }
        // Modal, like Now Playing. An overlay left the rows in the focus
        // hierarchy: a swipe took focus behind the sheet, Menu could then
        // close the page with the sheet still open, and closing it sent
        // focus to the first row. A cover takes them out while it is up
        // and gives focus back to the row that opened it. The sheets dim
        // the page themselves, so the cover stays see-through.
        .fullScreenCover(item: $openLink) { link in
            ShareSheet(
                heading: link.title,
                url: link.url,
                onDismiss: { openLink = nil }
            )
            .presentationBackground(.clear)
            .onPlayPauseCommand { playback.togglePlayback() }
        }
        .fullScreenCover(isPresented: $showContact) {
            ContactSheet(onDismiss: { showContact = false })
                .presentationBackground(.clear)
                .onPlayPauseCommand { playback.togglePlayback() }
        }
    }

    // MARK: - Rows

    /// A row of the list: its icon and name, and its value or what a press
    /// opens on the right, as in Apple TV's Settings.
    private func valueRow(
        _ title: String,
        icon: String,
        value: String,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            HStack(spacing: Theme.Spacing.md) {
                Image(systemName: icon)
                    .foregroundStyle(Theme.primary)
                    .frame(width: 44)
                Text(title)
                Spacer(minLength: Theme.Spacing.md)
                Text(value)
                    .foregroundStyle(.secondary)
            }
            .font(.system(size: 28, weight: .medium))
        }
    }

    @ViewBuilder
    private func choiceSheet(for setting: Setting) -> some View {
        switch setting {
        case .seekMode:
            ChoiceSheet(
                title: "Încărcare în avans",
                explanation: "Cât de departe în urma transmisiunii live se ascultă radioul.",
                choices: SeekMode.allCases.map {
                    .init(value: $0, label: $0.label, detail: $0.explanation)
                },
                selection: Binding(get: { seekMode }, set: choose),
                onClose: { openChoice = nil }
            )
        case .playerIdle:
            delaySheet(
                "În player",
                explanation: "După cât timp fără să apeși vreun buton playerul își ascunde butoanele și arată imaginea, melodia și ora.",
                choices: AmbientSettings.playerIdleChoices,
                value: $ambient.playerIdleDelay
            )
        case .screensaver:
            delaySheet(
                "Pe ecranul principal",
                explanation: "După cât timp fără să apeși vreun buton, cât se ascultă ceva, ecranul principal trece în ecranul de repaus.",
                choices: AmbientSettings.screensaverChoices,
                value: $ambient.screensaverDelay
            )
        case .verseDelay:
            delaySheet(
                "Arată versetul",
                explanation: "Cât nu se ascultă nimic, după cât timp fără să apeși vreun buton ecranul de repaus arată versetul zilei.",
                choices: AmbientSettings.verseChoices,
                value: $ambient.verseDelay
            )
        case .verseBackground:
            ChoiceSheet(
                title: "Fundalul versetului",
                explanation: "Imaginea din spatele versetului zilei.",
                choices: VerseBackground.allCases.map {
                    .init(value: $0, label: $0.label, detail: $0.explanation)
                },
                selection: $ambient.verseBackground,
                onClose: { openChoice = nil }
            )
        case .pictures:
            delaySheet(
                "Schimbă imaginea de fundal",
                explanation: "La ce interval apare treptat o altă imagine.",
                choices: AmbientSettings.pictureChoices,
                value: $ambient.pictureInterval
            )
        }
    }

    private func delaySheet(
        _ title: String,
        explanation: String,
        choices: [TimeInterval],
        value: Binding<TimeInterval>
    ) -> some View {
        ChoiceSheet(
            title: title,
            explanation: explanation,
            choices: choices.map { .init(value: $0, label: DelayLabel.text($0)) },
            selection: value,
            onClose: { openChoice = nil }
        )
    }

    // MARK: - Actions

    private func choose(_ mode: SeekMode) {
        guard mode != seekMode else { return }
        // Same event the iPhone app fires (`SettingsPage.dart`).
        Analytics.capture("button_clicked", properties: [
            "button_name": "buffer_size",
            "seek_mode": mode.rawValue,
            "platform": "apple_tv"
        ])
        seekMode = mode
    }

    private func openContact() {
        // Same event name the iPhone app fires (`SettingsPage.dart`).
        Analytics.capture("whatsapp_contact", properties: ["platform": "apple_tv"])
        showContact = true
    }

    private func openTerms() {
        guard let url = URL(string: "https://www.radiocrestin.ro/terms-of-service/") else { return }
        openLink = LegalLink(id: "terms",
                             title: "Termeni și condiții",
                             url: url)
    }

    private func openPrivacy() {
        guard let url = URL(string: "https://www.radiocrestin.ro/privacy-policy/") else { return }
        openLink = LegalLink(id: "privacy",
                             title: "Politica de confidențialitate",
                             url: url)
    }

    private func openWebsite() {
        guard let url = URL(string: "https://www.radiocrestin.ro") else { return }
        openLink = LegalLink(id: "site",
                             title: "Site web",
                             url: url)
    }

    private var appVersionString: String {
        let bundle = Bundle.main
        let v = bundle.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
        let b = bundle.infoDictionary?["CFBundleVersion"] as? String ?? "?"
        return "\(v) (\(b))"
    }
}

/// One setting's choices, on their own: its name, what it does, and a row
/// per choice, the chosen one checked. A press chooses and closes; Back
/// closes without a change.
struct ChoiceSheet<Value: Hashable>: View {
    struct Choice: Identifiable {
        let value: Value
        let label: String
        var detail: String? = nil
        var id: String { label }
    }

    let title: String
    let explanation: String
    let choices: [Choice]
    @Binding var selection: Value
    let onClose: () -> Void

    @FocusState private var focused: String?

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            Text(title)
                .font(.system(size: 44, weight: .heavy))
            Text(explanation)
                .font(.system(size: 24))
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            // Scrolls when there are many (a video's subtitle languages).
            ScrollView {
                VStack(spacing: Theme.Spacing.sm) {
                    ForEach(choices) { choice in
                        Button {
                            selection = choice.value
                            onClose()
                        } label: {
                            row(choice)
                        }
                        .focused($focused, equals: choice.id)
                    }
                }
                .padding(Theme.Spacing.md)
            }
            .scrollClipDisabled()
            .frame(maxHeight: 620)
            .fixedSize(horizontal: false, vertical: choices.count <= 6)
        }
        .frame(width: 900, alignment: .leading)
        .padding(Theme.Spacing.xxl)
        // The chosen one has the focus when the sheet opens.
        .defaultFocus($focused, choices.first { $0.value == selection }?.id)
    }

    private func row(_ choice: Choice) -> some View {
        HStack(spacing: Theme.Spacing.md) {
            VStack(alignment: .leading, spacing: 4) {
                Text(choice.label)
                    .font(.system(size: 28, weight: .semibold))
                if let detail = choice.detail {
                    Text(detail)
                        .font(.system(size: 20))
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: Theme.Spacing.md)
            Image(systemName: "checkmark")
                .font(.system(size: 26, weight: .bold))
                .opacity(choice.value == selection ? 1 : 0)
                .accessibilityHidden(true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityAddTraits(choice.value == selection ? .isSelected : [])
    }
}

/// The player's night modes, in one sheet: a dimmed screen while the
/// remote rests, and a sleep timer. A press sets a mode and keeps the
/// sheet open; Back closes it.
struct NightModesSheet: View {
    @ObservedObject var modes: NightModes

    private enum Row: Hashable {
        case dim(Bool)
        case sleep(TimeInterval)
    }

    @FocusState private var focused: Row?

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            Text("Moduri de noapte")
                .font(.system(size: 44, weight: .heavy))
            section(
                "Ecran întunecat",
                explanation: "După \(Int(NightModes.dimDelay)) secunde fără să apeși vreun buton, ecranul se întunecă; o apăsare îl luminează."
            ) {
                row("Oprit", isChosen: !modes.dimsScreen, id: .dim(false)) { modes.dimsScreen = false }
                row("Pornit", isChosen: modes.dimsScreen, id: .dim(true)) { modes.dimsScreen = true }
            }
            section("Somn", explanation: sleepExplanation) {
                ForEach(NightModes.sleepChoices, id: \.self) { delay in
                    row(DelayLabel.text(delay), isChosen: modes.sleepDelay == delay, id: .sleep(delay)) {
                        modes.setSleep(after: delay)
                    }
                }
            }
        }
        .frame(width: 1100, alignment: .leading)
        .padding(Theme.Spacing.xxl)
        .defaultFocus($focused, .sleep(modes.sleepDelay))
    }

    private var sleepExplanation: String {
        guard let sleepsAt = modes.sleepsAt else {
            return "După cât timp se oprește redarea și ecranul se stinge."
        }
        return "Redarea se oprește și ecranul se stinge la \(sleepsAt.formatted(date: .omitted, time: .shortened))."
    }

    private func section<Rows: View>(
        _ title: String,
        explanation: String,
        @ViewBuilder rows: () -> Rows
    ) -> some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
            Text(title)
                .font(.system(size: 30, weight: .bold))
            Text(explanation)
                .font(.system(size: 22))
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            // One line of choices: the whole sheet fits without scrolling.
            HStack(spacing: Theme.Spacing.sm) { rows() }
                .padding(.vertical, Theme.Spacing.sm)
        }
    }

    private func row(
        _ label: String,
        isChosen: Bool,
        id: Row,
        action: @escaping () -> Void
    ) -> some View {
        styled(
            Button(action: action) {
                Text(label)
                    .font(.system(size: 24, weight: isChosen ? .bold : .medium))
                    .padding(.horizontal, Theme.Spacing.sm)
            },
            isChosen: isChosen
        )
        .buttonBorderShape(.capsule)
        .focused($focused, equals: id)
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }

    /// The chosen one filled in the brand's pink, as the play button.
    @ViewBuilder
    private func styled(_ button: some View, isChosen: Bool) -> some View {
        if isChosen {
            button.buttonStyle(.borderedProminent).tint(Theme.primary)
        } else {
            button.buttonStyle(.bordered)
        }
    }
}
