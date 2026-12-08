import Foundation

/// The listener's subtitles, kept across videos and launches: a language,
/// or off; none until they first choose. And the rule that gives it to a
/// new video: the subtitles in that language when the video has them.
enum SubtitleMemory {
    enum Choice: Equatable {
        case off
        /// A language tag, as the stream names it ("en", "fr-FR").
        case language(String)
    }

    /// A video's subtitles, as the rule reads them.
    struct Track: Equatable {
        let language: String?
        /// For the deaf and hard of hearing (SDH): they also describe the
        /// music and the sounds.
        let isSDH: Bool
    }

    enum Decision: Equatable {
        case off
        /// The track at this index.
        case show(Int)
        /// What AVFoundation chose by the system's settings: the listener
        /// has not chosen yet, or this video lacks their language.
        case systemChoice
    }

    /// Cleared by Settings' "Valori implicite" (`SettingsDefaults`).
    static let key = "tv.subtitleLanguage"
    private static let offValue = "off"

    static func saved(in defaults: UserDefaults) -> Choice? {
        switch defaults.string(forKey: key) {
        case nil, "": nil
        case offValue?: .off
        case let language?: .language(language)
        }
    }

    static func save(_ choice: Choice, in defaults: UserDefaults) {
        switch choice {
        case .off: defaults.set(offValue, forKey: key)
        case .language(let language): defaults.set(language, forKey: key)
        }
    }

    static func decision(for choice: Choice?, among tracks: [Track]) -> Decision {
        switch choice {
        case nil: .systemChoice
        case .off: .off
        case .language(let language):
            track(for: language, among: tracks).map(Decision.show) ?? .systemChoice
        }
    }

    /// The track in `language`: one with the same tag, or else one in the
    /// same language ("en" for "en-US", "eng"), its plain subtitles before
    /// its SDH.
    static func track(for language: String, among tracks: [Track]) -> Int? {
        let sameTag = tracks.indices.filter {
            tracks[$0].language?.lowercased() == language.lowercased()
        }
        let base = baseLanguage(language)
        let sameLanguage = tracks.indices.filter {
            tracks[$0].language.map(baseLanguage) == base
        }
        let candidates = sameTag.isEmpty ? sameLanguage : sameTag
        return candidates.first { !tracks[$0].isSDH } ?? candidates.first
    }

    /// "en" for "en", "en-US", "EN_us" and "eng".
    static func baseLanguage(_ tag: String) -> String {
        let code = tag.split(whereSeparator: { $0 == "-" || $0 == "_" })
            .first.map(String.init)?.lowercased() ?? tag.lowercased()
        return Locale.LanguageCode(code).identifier(.alpha2) ?? code
    }
}
