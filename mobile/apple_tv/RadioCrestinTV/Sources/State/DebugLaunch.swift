#if DEBUG
import Foundation

/// A debug build launched with `-openStation <slug>` plays that station
/// and rests on its playing screen, as a Top Shelf link does: for
/// simulator screenshots of the playing screen. `simctl openurl` does the
/// same, but tvOS asks first ("Open in …?"), and only a remote answers.
enum DebugLaunch {
    static var stationLink: URL? {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: "-openStation"),
              arguments.indices.contains(index + 1)
        else { return nil }
        return URL(string: "radiocrestin://\(arguments[index + 1])")
    }
}
#endif
