#if DEBUG
import Foundation

/// Launch arguments of a debug build, for simulator screenshots:
/// `-openStation <slug>` plays that station and rests on its playing
/// screen, as a Top Shelf link does (`simctl openurl` does the same, but
/// tvOS asks first, "Open in …?", and only a remote answers);
/// `-songTitle <text>` and `-songArtist <text>` name the song shown, to try
/// a long one; `-openReviews 1` opens that station's reviews over its page,
/// `-reviewStars <0-5>` and `-reviewMessage <text>` the form over them,
/// filled in (never sent).
enum DebugLaunch {
    static var stationLink: URL? {
        value(of: "-openStation").flatMap { URL(string: "radiocrestin://\($0)") }
    }

    static var songTitle: String? { value(of: "-songTitle") }

    static var songArtist: String? { value(of: "-songArtist") }

    static var opensReviews: Bool { value(of: "-openReviews") != nil }

    static var reviewStars: Int? {
        value(of: "-reviewStars").flatMap(Int.init).map { min(max($0, 0), 5) }
    }

    static var reviewMessage: String? { value(of: "-reviewMessage") }

    private static func value(of name: String) -> String? {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: name),
              arguments.indices.contains(index + 1)
        else { return nil }
        return arguments[index + 1]
    }
}
#endif
