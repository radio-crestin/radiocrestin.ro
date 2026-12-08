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
    /// Which stations the app shows (`AppState.stationFilter`).
    @Binding var stationFilter: StationFilter
    /// The home screen's layout and categories (`AppState.homeDisplay`).
    @Binding var homeDisplay: HomeDisplay
    /// The catalog the station picker lists, read when it opens. Not
    /// observed, for the reason `seekMode` is a binding.
    let catalog: AppState
    /// The idle mode's delays and the background pictures' pace.
    @ObservedObject var ambient: AmbientSettings
    /// The night hours: dimmed, night pictures only.
    @ObservedObject var nightModes: NightModes
    /// The fireplace: its corner button and its crackle's level.
    @ObservedObject var fireplace: FireplaceSettings
    /// The fire's files: downloading, here, or failed.
    @ObservedObject var fireplaceFiles: BackgroundVideoStore
    /// Toggles playback on the Siri Remote's Play/Pause while a sheet is
    /// up: the page's own handler does not reach into a full-screen cover.
    /// The coordinator rather than a closure: the root would hand over a
    /// new closure on every render, and SwiftUI then redraws the page.
    let playback: PlaybackCoordinator
    let onBack: () -> Void

    @State private var openLink: LegalLink?
    @State private var showContact = false
    @State private var openChoice: Setting?
    @State private var openSection: Section?
    @State private var confirmsReset = false
    @State private var stationPicker: StationPickerList?
    @State private var categoryPicker: CategoryPickerList?
    /// The page opens on its first row, as Apple TV's Settings does.
    @FocusState private var firstRowFocused: Bool
    /// The page's left side, which a move left from the rows reaches.
    @FocusState private var leftSideFocused: Bool
    @FocusState private var backFocused: Bool

    /// The open station picker, with the catalog as it was when it opened:
    /// a metadata sync then does not redraw the list under the focus.
    private struct StationPickerList: Identifiable {
        let id = UUID()
        let stations: [Station]
    }

    /// The open category list, with the categories as they were when it
    /// opened.
    private struct CategoryPickerList: Identifiable {
        let id = UUID()
        let categories: [CategoryPickerSheet.Category]
    }

    /// A page opened as a QR code.
    private struct LegalLink: Identifiable {
        let id: String
        /// The QR sheet's title: the name of the row that opened it, since
        /// the sheet shows a page, not a station to share.
        let title: String
        let url: URL
        /// The terms and the privacy policy show as text on the TV.
        var readsOnTV = false
    }

    /// A group of settings in a modal of its own, opened from its row.
    private enum Section: String, Identifiable {
        case stations, categories, night, screensaver, verse, fireplace, legal
        var id: String { rawValue }
    }

    /// A setting whose choices open on their own.
    private enum Setting: String, Identifiable {
        case seekMode, stationFilter, layout, categories, screensaver, pictures, verseDelay, verseBackground
        case restingLyrics
        case nightHours, nightStart, nightEnd, nightDim
        case fireplace, fireplaceSound
        var id: String { rawValue }
    }

    var body: some View {
        // Apple TV's Settings: the page's icon and name on the left, the
        // rows on the right in groups, each a filled plate that turns
        // white in focus.
        HStack(alignment: .center, spacing: 80) {
            pageMark
                .frame(maxHeight: .infinity)
                // Under "Înapoi", not behind it: a move from the button
                // must not land on it and come back.
                .overlay { backOnArrival.padding(.top, 150) }
            ScrollView {
                VStack(alignment: .leading, spacing: 44) {
                    group("Redare") {
                        valueRow("Încărcare în avans", icon: "clock.arrow.circlepath",
                                 value: seekMode.label) { openChoice = .seekMode }
                            .focused($firstRowFocused)
                    }
                    group("Afișare") {
                        valueRow("Posturi afișate", icon: "square.grid.2x2",
                                 value: stationFilter.summary) { openSection = .stations }
                        valueRow("Aranjare", icon: "rectangle.grid.3x2",
                                 value: homeDisplay.layout.label) { openChoice = .layout }
                        valueRow("Categorii", icon: "rectangle.stack",
                                 value: homeDisplay.categoriesSummary) { openSection = .categories }
                        valueRow("Mod de noapte", icon: "moon.stars",
                                 value: nightHoursLabel) { openSection = .night }
                        valueRow("Ecran de redare", icon: "sparkles.tv",
                                 value: DelayLabel.text(ambient.screensaverDelay)) { openSection = .screensaver }
                        valueRow("Versetul zilei", icon: "book",
                                 value: DelayLabel.text(ambient.verseDelay)) { openSection = .verse }
                        valueRow("Șemineu", icon: "flame",
                                 value: fireplaceLabel) { openSection = .fireplace }
                    }
                    group("Ajutor") {
                        valueRow("Scrie-ne pe WhatsApp", icon: "message.fill",
                                 value: "Cod QR", action: openContact)
                        valueRow("Legal", icon: "doc.text",
                                 value: "") { openSection = .legal }
                    }
                    group("Despre aplicație") {
                        valueRow("Versiune", icon: "info.circle",
                                 value: appVersionString, showsChevron: false, action: {})
                        valueRow("Valori implicite", icon: "arrow.counterclockwise",
                                 value: "", action: { confirmsReset = true })
                    }
                }
                .padding(.vertical, 60)
                .padding(.horizontal, 24)
            }
            .scrollClipDisabled()
            .frame(width: 1000)
            // Right from "Înapoi", over the rows' top, reaches them.
            .focusSection()
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .overlay(alignment: .topLeading) {
            BackButton(action: onBack)
                .focused($backFocused)
                .padding(Theme.Spacing.lg)
        }
        .defaultFocus($firstRowFocused, true)
        .alert("Revii la valorile implicite?", isPresented: $confirmsReset) {
            Button("Revino", role: .destructive, action: resetToDefaults)
            Button("Anulează", role: .cancel) {}
        } message: {
            Text("Setările de redare, de repaus, ale versetului, de noapte și șemineul. Favoritele, posturile afișate, aranjarea și categoriile rămân.")
        }
        // The page's own choice (playback); a section's open over it.
        .sheet(item: choice(inSection: false)) { setting in
            choiceSheet(for: setting)
                .onPlayPauseCommand { playback.togglePlayback() }
        }
        .sheet(item: $openSection) { section in
            sectionSheet(section)
                .onPlayPauseCommand { playback.togglePlayback() }
                // Opened from the section, over it: it stays underneath.
                .sheet(item: choice(inSection: true)) { setting in
                    choiceSheet(for: setting)
                        .onPlayPauseCommand { playback.togglePlayback() }
                }
                .fullScreenCover(item: $openLink) { link in
                    Group {
                        if link.readsOnTV {
                            LegalTextSheet(title: link.title, url: link.url, onClose: { openLink = nil })
                        } else {
                            ShareSheet(heading: link.title, url: link.url, onDismiss: { openLink = nil })
                        }
                    }
                    .presentationBackground(.clear)
                    .onPlayPauseCommand { playback.togglePlayback() }
                }
        }
        .fullScreenCover(isPresented: $showContact) {
            ContactSheet(onDismiss: { showContact = false })
                .presentationBackground(.clear)
                .onPlayPauseCommand { playback.togglePlayback() }
        }
    }

    // MARK: - Rows

    /// Left from the rows, by a swipe or a click, reaches "Înapoi": the
    /// left side takes the focus, out of sight, and hands it up to the
    /// button, which a press then uses. A swipe sends no move command,
    /// only the focus engine moves, so something there must take it.
    private var backOnArrival: some View {
        Color.clear
            .contentShape(Rectangle())
            .focusable()
            .focused($leftSideFocused)
            .onChange(of: leftSideFocused) { _, arrived in
                if arrived { backFocused = true }
            }
            .accessibilityHidden(true)
    }

    /// The page's icon and name, large, as Apple TV's Settings shows its
    /// own on the left.
    private var pageMark: some View {
        VStack(spacing: Theme.Spacing.lg) {
            Image(systemName: "gearshape.fill")
                .font(.system(size: 150, weight: .regular))
                .foregroundStyle(.white.opacity(0.9))
                .frame(width: 300, height: 300)
                .background(
                    LinearGradient(colors: [Color(white: 0.45), Color(white: 0.25)],
                                   startPoint: .top, endPoint: .bottom),
                    in: RoundedRectangle(cornerRadius: 64)
                )
                .accessibilityHidden(true)
            Text("Setări")
                .font(.system(size: 48, weight: .bold))
                .foregroundStyle(Theme.textPrimary)
        }
        .frame(width: 560)
    }

    /// The open choice, presented by the page or by the open section:
    /// one presentation each, so that a choice stacks over its section.
    private func choice(inSection: Bool) -> Binding<Setting?> {
        Binding(
            get: { (openSection != nil) == inSection ? openChoice : nil },
            set: { openChoice = $0 }
        )
    }

    /// A section's settings in a modal: its rows, a note, and "Gata".
    @ViewBuilder
    private func sectionSheet(_ section: Section) -> some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            switch section {
            case .stations:
                group("Posturi afișate", footer: stationsFooter) {
                    valueRow("Ce posturi se văd", icon: "square.grid.2x2",
                             value: stationFilter.mode.label) { openChoice = .stationFilter }
                    if stationFilter.mode != .all {
                        valueRow(pickerRowTitle, icon: "checklist",
                                 value: "\(stationFilter.picked.count)",
                                 action: openStationPicker)
                    }
                }
                // Over the section, which stays underneath.
                .fullScreenCover(item: $stationPicker) { list in
                    StationPickerSheet(
                        filter: $stationFilter,
                        stations: list.stations,
                        onClose: { stationPicker = nil }
                    )
                    .presentationBackground(.clear)
                    .onPlayPauseCommand { playback.togglePlayback() }
                }
            case .categories:
                group("Categorii", footer: categoriesFooter) {
                    valueRow("Ce categorii se văd", icon: "rectangle.stack",
                             value: homeDisplay.categories.label) { openChoice = .categories }
                    if homeDisplay.categories == .hideSome {
                        valueRow("Alege categoriile ascunse", icon: "checklist",
                                 value: "\(homeDisplay.hiddenCategories.count)",
                                 action: openCategoryPicker)
                    }
                }
                .fullScreenCover(item: $categoryPicker) { list in
                    CategoryPickerSheet(
                        display: $homeDisplay,
                        categories: list.categories,
                        onClose: { categoryPicker = nil }
                    )
                    .presentationBackground(.clear)
                    .onPlayPauseCommand { playback.togglePlayback() }
                }
            case .night:
                group("Mod de noapte", footer: nightFooter) {
                    valueRow("Orele de noapte", icon: "moon.stars",
                             value: nightHoursLabel) { openChoice = .nightHours }
                    if nightModes.hasNightHours {
                        valueRow("Începe la", icon: "sunset",
                                 value: DelayLabel.hour(nightModes.nightStart)) { openChoice = .nightStart }
                        valueRow("Se termină la", icon: "sunrise",
                                 value: DelayLabel.hour(nightModes.nightEnd)) { openChoice = .nightEnd }
                        valueRow("Întunecare", icon: "circle.lefthalf.filled",
                                 value: Self.dimLabel(nightModes.nightDim)) { openChoice = .nightDim }
                    }
                }
            case .screensaver:
                group("Ecran de redare") {
                    valueRow("Pornește după", icon: "sparkles.tv",
                             value: DelayLabel.text(ambient.screensaverDelay)) { openChoice = .screensaver }
                    valueRow("Schimbă imaginea de fundal", icon: "photo.on.rectangle",
                             value: DelayLabel.text(ambient.pictureInterval)) { openChoice = .pictures }
                    valueRow("Versuri pe ecranul de redare", icon: "quote.bubble",
                             value: ambient.showsRestingLyrics ? "Pornit" : "Oprit") { openChoice = .restingLyrics }
                }
            case .verse:
                group("Versetul zilei") {
                    valueRow("Arată versetul", icon: "book",
                             value: DelayLabel.text(ambient.verseDelay)) { openChoice = .verseDelay }
                    valueRow("Fundal", icon: "photo",
                             value: ambient.verseBackground.label) { openChoice = .verseBackground }
                }
            case .fireplace:
                group("Șemineu", footer: fireplaceFooter) {
                    valueRow("Șemineu în meniu", icon: "flame",
                             value: fireplace.isAvailable ? "Afișat" : "Ascuns") {
                        openChoice = .fireplace
                    }
                    if fireplace.isAvailable {
                        valueRow("Sunet șemineu", icon: "speaker.wave.1",
                                 value: fireplace.soundLevel.label) { openChoice = .fireplaceSound }
                    }
                }
            case .legal:
                group("Legal") {
                    valueRow("Termeni și condiții", icon: "doc.text",
                             value: "", action: openTerms)
                    valueRow("Politica de confidențialitate", icon: "lock.shield",
                             value: "", action: openPrivacy)
                    valueRow("Site web", icon: "globe",
                             value: "radiocrestin.ro", action: openWebsite)
                }
            }
            DoneButton(fillsWidth: true) { openSection = nil }
                .padding(.top, Theme.Spacing.md)
        }
        .frame(width: 900)
        .padding(Theme.Spacing.xxl)
    }

    /// A group of rows under its title, with a note under them.
    private func group<Rows: View>(
        _ title: String,
        footer: String? = nil,
        @ViewBuilder rows: () -> Rows
    ) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title)
                .font(.system(size: 26, weight: .semibold))
                .foregroundStyle(Theme.textSecondary)
                .padding(.leading, 20)
                .accessibilityAddTraits(.isHeader)
            rows()
            if let footer {
                Text(footer)
                    .font(.system(size: 20))
                    .foregroundStyle(Theme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
                    // tvOS centres a wrapped line inside a button.
                    .multilineTextAlignment(.leading)
                    .padding(.horizontal, 20)
            }
        }
    }

    /// A row: its icon and name, and its value on the right with a chevron
    /// to what a press opens, on a filled plate, as in Apple TV's Settings.
    private func valueRow(
        _ title: String,
        icon: String,
        value: String,
        showsChevron: Bool = true,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            HStack(spacing: Theme.Spacing.md) {
                Image(systemName: icon)
                    .frame(width: 44)
                Text(title)
                Spacer(minLength: Theme.Spacing.md)
                Text(value)
                    .foregroundStyle(.secondary)
                Image(systemName: "chevron.right")
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(.tertiary)
                    .opacity(showsChevron ? 1 : 0)
                    .accessibilityHidden(true)
            }
            .font(.system(size: 28, weight: .medium))
            .padding(.vertical, 6)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .buttonStyle(.bordered)
        .buttonBorderShape(.roundedRectangle(radius: 16))
    }

    private var pickerRowTitle: String {
        stationFilter.mode == .hideSome ? "Alege posturile ascunse" : "Alege posturile afișate"
    }

    private var stationsFooter: String {
        switch stationFilter.mode {
        case .all:
            return "Poți ascunde unele posturi sau poți păstra doar câteva. Postul care cântă nu se oprește."
        case .hideSome:
            return "Posturile ascunse dispar din toate listele, din Favorite și din Top Shelf. Rămân favorite și revin când le afișezi din nou."
        case .onlySome where stationFilter.only.isEmpty:
            return "Niciun post ales încă, așa că se văd toate. Alege posturile pe care vrei să le vezi."
        case .onlySome:
            return "Se văd doar posturile alese, în toate listele și în Top Shelf. Celelalte rămân favorite, dacă erau, și revin când le afișezi din nou."
        }
    }

    private var categoriesFooter: String {
        switch homeDisplay.categories {
        case .all: "Poți păstra doar „Pentru tine” sau „Favorite”, sau poți ascunde unele categorii."
        case .forYouOnly: "Ecranul principal are un singur rând, „Pentru tine”, cu toate posturile."
        case .favoritesOnly: "Ecranul principal are doar posturile tale favorite."
        case .hideSome: "Categoriile ascunse nu mai apar pe ecranul principal; posturile lor rămân în celelalte."
        }
    }

    /// The categories the stations shown fill, "Favorite" and "Pentru
    /// tine" among them, as the home screen orders them.
    private func openCategoryPicker() {
        let categories = catalog.categoryShelves.map {
            CategoryPickerSheet.Category(
                key: $0.categoryKey, title: $0.title, stationCount: $0.stations.count
            )
        }
        categoryPicker = CategoryPickerList(categories: categories)
    }

    /// The picker lists the whole catalog by name, hidden stations too.
    private func openStationPicker() {
        let stations = catalog.stations.sorted {
            $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending
        }
        stationPicker = StationPickerList(stations: stations)
    }

    private var nightHoursLabel: String {
        nightModes.hasNightHours
            ? "\(DelayLabel.hour(nightModes.nightStart)) – \(DelayLabel.hour(nightModes.nightEnd))"
            : "Oprit"
    }

    private var nightFooter: String {
        nightModes.hasNightHours
            ? "Între aceste ore ecranul de redare e mai întunecat și apar doar imagini de noapte."
            : "Pornește-le ca ecranul să se întunece seara și să apară doar imagini de noapte."
    }

    /// "Pornit · Încet", "Oprit", "Ascuns", "Se descarcă · 40%".
    private var fireplaceLabel: String {
        if let state = Self.fireplaceState(isShown: fireplace.isAvailable, isOn: fireplace.isOn,
                                           files: fireplaceFiles.files) {
            return state
        }
        return fireplace.soundLevel == .off ? "Pornit" : "Pornit · \(fireplace.soundLevel.label)"
    }

    /// The fireplace's value when it is not simply burning: its button
    /// hidden, the fire out, its files on their way, or their download
    /// failed. From its stream it burns already (the footer says how far
    /// its copy is).
    static func fireplaceState(
        isShown: Bool, isOn: Bool, files: BackgroundVideoStore.FilesState
    ) -> String? {
        guard isShown else { return "Ascuns" }
        guard isOn else { return "Oprit" }
        switch files {
        case let .downloading(fraction): return "Se descarcă · \(Int((fraction * 100).rounded()))%"
        case .failed: return "Nu s-a descărcat"
        case .idle, .streaming, .ready: return nil
        }
    }

    private var fireplaceFooter: String {
        guard fireplace.isAvailable else {
            return "Ascuns, șemineul nu mai apare în meniul de sub Setări și focul rămâne stins."
        }
        switch fireplace.isOn ? fireplaceFiles.files : .idle {
        case .downloading:
            return "Focul se descarcă o singură dată pe Apple TV, apoi pornește de aici, fără internet."
        case let .streaming(fraction):
            return Self.streamingFooter(fraction)
        case .failed:
            return "Focul nu s-a putut descărca. Încercăm din nou peste câteva minute; „Reîncearcă șemineul”, în meniul de sub Setări, încearcă imediat."
        case .idle, .ready:
            return "„Pornește șemineul”, în meniul de sub Setări din colțul de sus, aprinde un foc de șemineu în locul imaginilor de fundal, cu trosnetul lui încet sub radio, doar cât cântă radioul; „Oprește șemineul” îl stinge."
        }
    }

    /// While the fire burns from its stream: where it comes from, and how
    /// far its copy on this Apple TV is (the same words as on Android TV).
    static func streamingFooter(_ fraction: Double) -> String {
        "Focul vine acum de pe internet și se păstrează pe Apple TV (\(Int((fraction * 100).rounded()))%), apoi pornește de aici, fără internet."
    }

    static func dimLabel(_ level: Double) -> String {
        switch level {
        case ..<0.3: "Ușoară"
        case ..<0.45: "Medie"
        case ..<0.6: "Puternică"
        default: "Foarte puternică"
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
        case .stationFilter:
            ChoiceSheet(
                title: "Posturi afișate",
                explanation: "Ce posturi apar în aplicație. Alegerea rămâne pe acest Apple TV.",
                choices: StationFilter.Mode.allCases.map {
                    .init(value: $0, label: $0.label, detail: $0.explanation)
                },
                selection: $stationFilter.mode,
                onClose: { openChoice = nil }
            )
        case .layout:
            ChoiceSheet(
                title: "Aranjare",
                explanation: "Cum stau posturile pe ecranul principal.",
                choices: HomeDisplay.Layout.allCases.map {
                    .init(value: $0, label: $0.label, detail: $0.explanation)
                },
                selection: $homeDisplay.layout,
                onClose: { openChoice = nil }
            )
        case .categories:
            ChoiceSheet(
                title: "Categorii",
                explanation: "Ce categorii apar pe ecranul principal. Alegerea rămâne pe acest Apple TV.",
                choices: HomeDisplay.Categories.allCases.map {
                    .init(value: $0, label: $0.label, detail: $0.explanation)
                },
                selection: $homeDisplay.categories,
                onClose: { openChoice = nil }
            )
        case .screensaver:
            delaySheet(
                "Ecran de redare",
                explanation: "După cât timp fără să apeși vreun buton aplicația trece în ecranul de redare: imaginea, melodia și ora.",
                choices: AmbientSettings.screensaverChoices,
                value: $ambient.screensaverDelay
            )
        case .verseDelay:
            delaySheet(
                "Arată versetul",
                explanation: "Cât nu se ascultă nimic, după cât timp fără să apeși vreun buton ecranul de redare arată versetul zilei.",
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
        case .nightHours:
            ChoiceSheet(
                title: "Orele de noapte",
                explanation: "Între orele alese ecranul de redare e mai întunecat și apar doar imagini de noapte.",
                choices: [
                    .init(value: true, label: "Pornit"),
                    .init(value: false, label: "Oprit"),
                ],
                selection: $nightModes.hasNightHours,
                onClose: { openChoice = nil }
            )
        case .nightStart:
            hourSheet("Începe la", choices: NightModes.startChoices, value: $nightModes.nightStart)
        case .nightEnd:
            hourSheet("Se termină la", choices: NightModes.endChoices, value: $nightModes.nightEnd)
        case .nightDim:
            ChoiceSheet(
                title: "Întunecare",
                explanation: "Cât de întunecat e ecranul în orele de noapte.",
                choices: NightModes.dimLevels.map { .init(value: $0, label: Self.dimLabel($0)) },
                selection: $nightModes.nightDim,
                onClose: { openChoice = nil }
            )
        case .fireplace:
            ChoiceSheet(
                title: "Șemineu în meniu",
                explanation: "„Pornește șemineul”, în meniul care se deschide sub Setări în colțul de sus al listei și al paginii postului, aprinde un foc de șemineu în spatele lor, în locul imaginilor de fundal; „Oprește șemineul” îl stinge.",
                choices: [
                    .init(value: true, label: "Afișat"),
                    .init(value: false, label: "Ascuns"),
                ],
                selection: Binding(get: { fireplace.isAvailable }, set: fireplace.setAvailable),
                onClose: { openChoice = nil }
            )
        case .fireplaceSound:
            ChoiceSheet(
                title: "Sunet șemineu",
                explanation: "Cât de tare trosnește focul sub radio. Se aude doar cât cântă radioul.",
                choices: FireplaceSoundLevel.allCases.map {
                    .init(value: $0, label: $0.label, detail: $0.explanation)
                },
                selection: $fireplace.soundLevel,
                onClose: { openChoice = nil }
            )
        case .restingLyrics:
            ChoiceSheet(
                title: "Versuri pe ecranul de redare",
                explanation: "Când melodia are versuri, ecranul de redare le arată pe măsură ce se cântă. Oprit, ecranul arată doar că melodia are versuri; le poți deschide de pe pagina postului.",
                choices: [
                    .init(value: true, label: "Pornit"),
                    .init(value: false, label: "Oprit"),
                ],
                selection: $ambient.showsRestingLyrics,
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

    private func hourSheet(_ title: String, choices: [Int], value: Binding<Int>) -> some View {
        ChoiceSheet(
            title: title,
            explanation: "Orele de noapte trec de miezul nopții.",
            choices: choices.map { .init(value: $0, label: DelayLabel.hour($0)) },
            selection: value,
            onClose: { openChoice = nil }
        )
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

    private func resetToDefaults() {
        SettingsDefaults.reset()
        seekMode = .default
        ambient.resetToDefaults()
        nightModes.resetToDefaults()
        fireplace.resetToDefaults()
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
                             url: url,
                             readsOnTV: true)
    }

    private func openPrivacy() {
        guard let url = URL(string: "https://www.radiocrestin.ro/privacy-policy/") else { return }
        openLink = LegalLink(id: "privacy",
                             title: "Politica de confidențialitate",
                             url: url,
                             readsOnTV: true)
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
/// per choice, the chosen one checked. A press chooses and closes;
/// "Anulează" or Back closes without a change.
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
                // tvOS centres a wrapped line inside a button.
                .multilineTextAlignment(.leading)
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
            .frame(maxHeight: 560)
            .fixedSize(horizontal: false, vertical: choices.count <= 6)
            Button("Anulează", action: onClose)
                .font(.system(size: 26, weight: .semibold))
                .buttonStyle(.bordered)
                .buttonBorderShape(.capsule)
                .frame(maxWidth: .infinity, alignment: .trailing)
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
                        // tvOS centres a wrapped line inside a button.
                        .multilineTextAlignment(.leading)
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
/// sheet open; "Gata" or Back closes it.
struct NightModesSheet: View {
    @ObservedObject var modes: NightModes
    let onClose: () -> Void

    private enum Row: Hashable {
        case sleep(TimeInterval)
    }

    @FocusState private var focused: Row?

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            Text("Moduri de noapte")
                .font(.system(size: 44, weight: .heavy))
            section("Somn", explanation: sleepExplanation) {
                ForEach(NightModes.sleepChoices, id: \.self) { delay in
                    row(DelayLabel.text(delay), isChosen: modes.sleepDelay == delay, id: .sleep(delay)) {
                        modes.setSleep(after: delay)
                    }
                }
            }
        }
        .overlay(alignment: .topTrailing) {
            Button("Gata", action: onClose)
                .font(.system(size: 26, weight: .semibold))
                .buttonStyle(.bordered)
                .buttonBorderShape(.capsule)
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
                // tvOS centres a wrapped line inside a button.
                .multilineTextAlignment(.leading)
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
