import UIKit

/// Which synced lines the resting screen shows (`AmbientLyrics`): the one
/// being sung, large, and the next one, faint, rising into its place when
/// its time comes.
enum LyricsWindow {
    /// Lines shown under the sung one.
    static let after = 1

    /// The lines shown while `current` is sung. In the introduction (nil)
    /// the first one, waiting; past the last line, the last one.
    static func lines(around current: Int?, count: Int) -> Range<Int> {
        guard count > 0 else { return 0..<0 }
        guard let current else { return 0..<1 }
        let sung = min(max(current, 0), count - 1)
        return sung..<min(count, sung + after + 1)
    }

    /// How far `index` stands from the sung line: 0 for it, 1 for the next
    /// one. In the introduction the first line is the next one.
    static func distance(of index: Int, from current: Int?) -> Int {
        index - (current ?? -1)
    }

    /// How bright a line is: the sung one fully, the next one faintly.
    static func opacity(atDistance distance: Int) -> Double {
        switch distance {
        case 0: 1
        case 1: 0.32
        default: 0
        }
    }
}

/// How a lyrics line is laid out on the resting screen: once, at a size
/// that keeps it on one line in the lyrics' room, sung or not. Being sung
/// only scales and brightens it, so it never wraps differently as it
/// comes (the user: "make sure that it's not wrapping on next line when
/// highlighted").
enum LyricLineFit {
    /// The sung line's size: readable across the room.
    static let sungSize: CGFloat = 64
    /// A long line is set smaller to stay on one line, down to this; past
    /// it, it takes two.
    static let minimumSize: CGFloat = 44
    /// The next line, drawn at the sung line's layout, scaled down.
    static let hintScale: CGFloat = 0.6

    static func font(ofSize size: CGFloat) -> UIFont {
        .systemFont(ofSize: size, weight: .bold)
    }

    /// The size `text` is laid out at in `room`: the sung size when it
    /// fits on one line, else as much smaller as it needs, not under the
    /// minimum. It doesn't depend on whether the line is sung.
    static func fontSize(for text: String, room: CGFloat) -> CGFloat {
        let width = textWidth(text, size: sungSize)
        // A little slack: the screen's text and this measure may differ by
        // a fraction of a point.
        let usable = room * 0.98
        guard room > 0, width > usable else { return sungSize }
        return max(minimumSize, (sungSize * usable / width).rounded(.down))
    }

    /// The scale a line is drawn at over its layout.
    static func scale(isSung: Bool) -> CGFloat {
        isSung ? 1 : hintScale
    }

    static func textWidth(_ text: String, size: CGFloat) -> CGFloat {
        (text as NSString).size(withAttributes: [.font: font(ofSize: size)]).width
    }

    /// How many lines `text` takes at `size` in `room`.
    static func lineCount(_ text: String, size: CGFloat, room: CGFloat) -> Int {
        let font = font(ofSize: size)
        let box = (text as NSString).boundingRect(
            with: CGSize(width: room, height: .greatestFiniteMagnitude),
            options: [.usesLineFragmentOrigin],
            attributes: [.font: font],
            context: nil
        )
        return max(1, Int((box.height / font.lineHeight).rounded()))
    }
}

/// Lyrics without times on the resting screen: a page of a line or two
/// at a time, never across verses, the next page every few seconds and the
/// first again after the last. All its lines are as bright: nothing
/// pretends to follow the singing.
enum PlainLyricsPages {
    /// Lines a page holds.
    static let linesPerPage = 2
    /// Long enough to read two lines from the sofa.
    static let interval: TimeInterval = 7

    /// The verses' lines, a page at a time.
    static func pages(of verses: [String]) -> [[String]] {
        verses.flatMap { verse -> [[String]] in
            let lines = verse.components(separatedBy: "\n")
                .map { $0.trimmingCharacters(in: .whitespaces) }
                .filter { !$0.isEmpty }
            return stride(from: 0, to: lines.count, by: linesPerPage).map {
                Array(lines[$0..<min(lines.count, $0 + linesPerPage)])
            }
        }
    }

    /// The page shown `elapsed` seconds into the song (or into the rest).
    static func page(at elapsed: TimeInterval, count: Int) -> Int {
        guard count > 0, elapsed.isFinite else { return 0 }
        return Int(max(0, elapsed) / interval) % count
    }
}

/// What the resting screen shows of a song's lyrics: its timed lines only
/// when it has some and the song's start is known, so they can follow the
/// singing; else its words a page at a time (`PlainLyricsPages`), which
/// never pretend to. Lyrics without times, as LRCLIB has for many songs,
/// are never shown as timed.
enum RestingWords: Equatable {
    case synced([LyricLine], songStart: Date)
    case pages([[String]])

    static func of(_ lyrics: SongLyrics, songStart: Date?) -> RestingWords? {
        if let lines = lyrics.synced, !lines.isEmpty, let songStart {
            return .synced(lines, songStart: songStart)
        }
        let verses = lyrics.verses.isEmpty
            ? SongLyrics.verses(of: (lyrics.synced ?? []).map(\.text).joined(separator: "\n"))
            : lyrics.verses
        let pages = PlainLyricsPages.pages(of: verses)
        return pages.isEmpty ? nil : .pages(pages)
    }
}
