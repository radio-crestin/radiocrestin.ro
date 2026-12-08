import Foundation

/// Which synced lines the resting screen shows (`AmbientLyrics`): a window
/// of five, the one just sung, the one being sung, and the three to come,
/// moving down the song a line at a time.
enum LyricsWindow {
    /// Lines shown above the sung one.
    static let before = 1
    /// Lines shown under it.
    static let after = 3

    /// The lines shown while `current` is sung. In the introduction (nil)
    /// the first lines, waiting; past the last line, the last ones.
    static func lines(around current: Int?, count: Int) -> Range<Int> {
        guard count > 0 else { return 0..<0 }
        guard let current else { return 0..<min(count, after + 1) }
        let sung = min(max(current, 0), count - 1)
        return max(0, sung - before)..<min(count, sung + after + 1)
    }

    /// How far `index` stands from the sung line: 0 for it, 1 for the next
    /// one, -1 for the one just sung. In the introduction the first line
    /// is the next one.
    static func distance(of index: Int, from current: Int?) -> Int {
        index - (current ?? -1)
    }

    /// How bright a line is at `distance`: the sung one fully, the next
    /// ones fading the further they are, the one sung dim.
    static func opacity(atDistance distance: Int) -> Double {
        switch distance {
        case 0: 1
        case 1: 0.6
        case 2: 0.4
        case -1: 0.35
        default: 0.28
        }
    }
}

/// Lyrics without times on the resting screen: one verse at a time, the
/// next one every few seconds, from the first again after the last.
enum VersePaging {
    /// Long enough to read a verse from the sofa.
    static let interval: TimeInterval = 9

    /// The verse shown `elapsed` seconds into the song (or into the rest).
    static func verse(at elapsed: TimeInterval, count: Int) -> Int {
        guard count > 0, elapsed.isFinite else { return 0 }
        return Int(max(0, elapsed) / interval) % count
    }
}
