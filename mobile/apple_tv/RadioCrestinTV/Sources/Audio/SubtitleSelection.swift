import AVFoundation
import MediaPlayer

/// The subtitles of the video that plays: those its stream carries (HLS
/// subtitle renditions, closed captions) and the one shown. The choice is
/// kept across videos and launches as a language, or as "off", and given
/// to each new video that has it; until the listener chooses, AVFoundation
/// picks by the system's accessibility settings.
@MainActor
final class SubtitleSelection: ObservableObject {
    struct Option: Identifiable, Equatable {
        let id: String
        /// Its name in Romanian ("Engleză").
        let name: String
        let language: String?
        fileprivate let media: AVMediaSelectionOption
    }

    @Published private(set) var options: [Option] = []
    @Published private(set) var selected: Option?

    private weak var item: AVPlayerItem?
    private var group: AVMediaSelectionGroup?
    private var loading: Task<Void, Never>?
    private let defaults: UserDefaults

    static let offID = "off"
    private static let savedLanguageKey = "tv.subtitleLanguage"
    private static let names = Locale(identifier: "ro_RO")

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    /// Reads the subtitles of `item`, the video that now plays (nil when
    /// none does), and applies the saved choice.
    func attach(to item: AVPlayerItem?) {
        loading?.cancel()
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
            self.applySavedChoice(to: item, in: group)
        }
    }

    /// Shows `option`, or no subtitles for nil, and keeps the choice.
    func choose(_ option: Option?) {
        guard let item, let group else { return }
        item.select(option?.media, in: group)
        selected = option
        defaults.set(option?.language ?? Self.offID, forKey: Self.savedLanguageKey)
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

    private func applySavedChoice(to item: AVPlayerItem, in group: AVMediaSelectionGroup) {
        switch defaults.string(forKey: Self.savedLanguageKey) {
        case Self.offID:
            item.select(nil, in: group)
            selected = nil
        case let language? where option(for: language) != nil:
            let option = option(for: language)
            item.select(option?.media, in: group)
            selected = option
        default:
            // What AVFoundation chose by the system's settings, unless it
            // is a closed caption track, which shows nothing here.
            let shown = item.currentMediaSelection.selectedMediaOption(in: group)
            selected = options.first { $0.media == shown }
            if shown != nil, selected == nil { item.select(nil, in: group) }
        }
    }

    /// The saved language's option: the same tag, or else the same
    /// language ("en" for "en-US"), its plain subtitles before its SDH.
    private func option(for language: String) -> Option? {
        if let same = options.first(where: { $0.language == language }) {
            return same
        }
        let base = Self.baseLanguage(language)
        let sameLanguage = options.filter {
            $0.language.map(Self.baseLanguage) == base
        }
        return sameLanguage.first {
            !$0.media.hasMediaCharacteristic(.describesMusicAndSoundForAccessibility)
        } ?? sameLanguage.first
    }

    private static func baseLanguage(_ tag: String) -> String {
        String(tag.split(separator: "-").first ?? Substring(tag)).lowercased()
    }

    /// "engleză" → "Engleză": Romanian writes language names in lower case.
    private static func capitalized(_ name: String) -> String {
        name.prefix(1).uppercased() + name.dropFirst()
    }
}
