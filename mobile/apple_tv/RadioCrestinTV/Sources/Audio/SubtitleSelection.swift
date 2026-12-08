import AVFoundation
import MediaPlayer

/// The subtitles of the video that plays: those its stream carries (HLS
/// subtitle renditions, closed captions) and the one shown. The listener's
/// choice is kept across videos and launches as a language, or as "off"
/// (`SubtitleMemory`), and given to each new video that has it; until the
/// listener chooses, AVFoundation picks by the system's settings.
@MainActor
final class SubtitleSelection: ObservableObject {
    struct Option: Identifiable, Equatable {
        let id: String
        /// Its name in Romanian ("Engleză").
        let name: String
        let language: String?
        fileprivate let media: AVMediaSelectionOption

        var track: SubtitleMemory.Track {
            SubtitleMemory.Track(
                language: language,
                isSDH: media.hasMediaCharacteristic(.describesMusicAndSoundForAccessibility)
            )
        }
    }

    @Published private(set) var options: [Option] = []
    @Published private(set) var selected: Option?

    private weak var item: AVPlayerItem?
    private var group: AVMediaSelectionGroup?
    private var loading: Task<Void, Never>?
    private var readiness: NSKeyValueObservation?
    private let defaults: UserDefaults

    static let offID = "off"
    private static let names = Locale(identifier: "ro_RO")

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    /// Reads the subtitles of `item`, the video that now plays (nil when
    /// none does), and gives it the saved choice.
    func attach(to item: AVPlayerItem?) {
        loading?.cancel()
        readiness = nil
        self.item = item
        group = nil
        options = []
        selected = nil
        guard let item else { return }
        loading = Task { [weak self] in
            let group = try? await item.asset.loadMediaSelectionGroup(for: .legible)
            guard let self, !Task.isCancelled, self.item === item, let group
            else { return }
            self.group = group
            self.options = Self.choosable(in: group)
            self.applySavedChoice()
            self.applySavedChoiceOnceReady(item)
        }
    }

    /// Shows `option`, or no subtitles for nil, and keeps the choice for
    /// the next videos.
    func choose(_ option: Option?) {
        guard item != nil, group != nil else { return }
        show(option)
        switch option {
        case nil: SubtitleMemory.save(.off, in: defaults)
        case let option?:
            // One without a language can't be found again in another video.
            if let language = option.language {
                SubtitleMemory.save(.language(language), in: defaults)
            }
        }
    }

    // MARK: - The system's Now Playing (the iPhone's remote, Control Center)

    /// The subtitles as the system offers them beside what plays: the
    /// iPhone's Apple TV remote shows its subtitles button with them.
    var nowPlayingGroup: MPNowPlayingInfoLanguageOptionGroup? {
        let languageOptions = options.compactMap { $0.media.makeNowPlayingInfoLanguageOption() }
        guard !languageOptions.isEmpty else { return nil }
        return MPNowPlayingInfoLanguageOptionGroup(
            languageOptions: languageOptions,
            defaultLanguageOption: nil,
            allowEmptySelection: true
        )
    }

    /// The subtitles shown, as the system names them; none when off.
    var nowPlayingSelection: [MPNowPlayingInfoLanguageOption] {
        selected?.media.makeNowPlayingInfoLanguageOption().map { [$0] } ?? []
    }

    /// The remote turned `languageOption` on, or off. False when it is not
    /// one of this video's subtitles.
    func apply(_ languageOption: MPNowPlayingInfoLanguageOption, enabled: Bool) -> Bool {
        guard languageOption.languageOptionType == .legible, !options.isEmpty
        else { return false }
        guard enabled else {
            choose(nil)
            return true
        }
        let automatic = languageOption.isAutomaticLegibleLanguageOption()
        let match = automatic
            ? option(for: Locale.preferredLanguages.first ?? "ro") ?? options.first
            : options.first {
                $0.media.makeNowPlayingInfoLanguageOption()?.identifier
                    == languageOption.identifier
            } ?? languageOption.languageTag.flatMap(option(for:))
        guard let match else { return false }
        choose(match)
        return true
    }

    // MARK: - The saved choice

    /// AVPlayer makes its own choice when the item turns ready to play, by
    /// the system's settings: before, the item reports the stream's
    /// default subtitles. The saved choice is given again then, and
    /// `selected` follows what really shows.
    private func applySavedChoiceOnceReady(_ item: AVPlayerItem) {
        readiness = item.observe(\.status, options: [.initial, .new]) {
            [weak self] item, _ in
            Task { @MainActor in
                guard let self, self.item === item, item.status == .readyToPlay
                else { return }
                self.readiness = nil
                self.applySavedChoice()
            }
        }
    }

    private func applySavedChoice() {
        guard let item, let group else { return }
        let saved = SubtitleMemory.saved(in: defaults)
        switch SubtitleMemory.decision(for: saved, among: options.map(\.track)) {
        case .off:
            show(nil)
        case .show(let index):
            show(options[index])
        case .systemChoice:
            // What AVFoundation chose, once it has (`applySavedChoiceOnceReady`),
            // unless it is a closed caption track, which shows nothing here.
            guard item.status == .readyToPlay else {
                selected = nil
                return
            }
            let shown = item.currentMediaSelection.selectedMediaOption(in: group)
            selected = options.first { $0.media == shown }
            if shown != nil, selected == nil { item.select(nil, in: group) }
        }
    }

    private func show(_ option: Option?) {
        guard let item, let group else { return }
        item.select(option?.media, in: group)
        selected = option
    }

    private func option(for language: String) -> Option? {
        SubtitleMemory.track(for: language, among: options.map(\.track))
            .map { options[$0] }
    }

    /// The ones a listener picks. Forced subtitles (signs, foreign lines)
    /// come with their language on their own; closed captions carried in
    /// the video (CEA-608) are left out, as the player's video layer
    /// draws none of them: chosen, they showed nothing.
    private static func choosable(in group: AVMediaSelectionGroup) -> [Option] {
        group.options
            .filter { !$0.hasMediaCharacteristic(.containsOnlyForcedSubtitles) }
            .filter { $0.mediaType != .closedCaption }
            .enumerated()
            .map { index, media in
                Option(
                    id: "\(index)-\(media.extendedLanguageTag ?? "")",
                    name: capitalized(media.displayName(with: names)),
                    language: media.extendedLanguageTag ?? media.locale?.identifier,
                    media: media
                )
            }
    }

    /// "engleză" → "Engleză": Romanian writes language names in lower case.
    private static func capitalized(_ name: String) -> String {
        name.prefix(1).uppercased() + name.dropFirst()
    }
}
