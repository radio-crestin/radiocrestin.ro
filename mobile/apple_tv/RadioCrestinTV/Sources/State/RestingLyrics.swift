import UIKit

/// When the resting screen moves on to a line: a little before it is
/// sung, so it can be read first (the user: "display things a bit faster,
/// even before saying that verse for a few seconds so that the brain can
/// read it and be prepared to sing it").
///
/// The rule: line `i` comes `lead` seconds before its time, but never
/// before the line before it is half sung, so a line being sung is not
/// left too early. It comes at `max(time(i) - lead, midpoint of line
/// i - 1)`: a long line gives the next one the whole lead, a short one
/// half its length. It is never later than its own time. The first line
/// comes `lead` early (before it, the screen already shows it waiting,
/// see `LyricsWindow`); the last one stays to the end.
enum LyricsLead {
    static let lead: TimeInterval = 2

    /// When line `index` becomes the sung line, in seconds into the song.
    static func comesAt(_ index: Int, in lines: [LyricLine]) -> TimeInterval {
        let time = lines[index].time
        guard index > 0 else { return time - lead }
        let midpointBefore = (lines[index - 1].time + time) / 2
        return max(time - lead, midpointBefore)
    }

    /// The line shown as sung `elapsed` seconds into the song (the heard
    /// time, `LyricsTiming.elapsed`); nil before the first one comes.
    static func shownLine(at elapsed: TimeInterval, in lines: [LyricLine]) -> Int? {
        lines.indices.last { comesAt($0, in: lines) <= elapsed }
    }
}

/// Which synced lines the resting screen shows (`AmbientLyrics`): the one
/// sung, bright, between the one before it and the one after it, dimmed;
/// the user: "make the lyrics, to have also the previous one". Before the
/// first line, the first two wait, dimmed, the first where the sung one
/// stands.
enum LyricsWindow {
    /// The brightness of the lines around the sung one.
    static let dim: Double = 0.5

    /// The line standing in the middle: the sung one, else the first.
    static func middle(_ current: Int?, count: Int) -> Int {
        guard count > 0 else { return 0 }
        return min(max(current ?? 0, 0), count - 1)
    }

    /// The lines in sight.
    static func lines(around current: Int?, count: Int) -> Range<Int> {
        guard count > 0 else { return 0..<0 }
        guard current != nil else { return 0..<min(count, 2) }
        let sung = middle(current, count: count)
        return max(0, sung - 1)..<min(count, sung + 2)
    }

    /// How bright line `index` is: the sung one fully, the ones beside it
    /// dimmed, the others out of sight.
    static func opacity(of index: Int, current: Int?, count: Int) -> Double {
        guard lines(around: current, count: count).contains(index) else { return 0 }
        return current != nil && index == middle(current, count: count) ? 1 : dim
    }
}

/// The size of the resting screen's lyrics: one for every line of a song,
/// sung or not (the user: "have the same font size and just the colors to
/// be a bit different for the active verse"), the largest at which all
/// its lines stay on one line in the lyrics' room.
enum LyricLineFit {
    /// Readable across the room.
    static let size: CGFloat = 60
    /// A song with a long line is set smaller, down to this; past it, that
    /// line takes two.
    static let minimumSize: CGFloat = 44

    static func font(ofSize size: CGFloat) -> UIFont {
        .systemFont(ofSize: size, weight: .bold)
    }

    /// The size `text` alone needs to stay on one line in `room`.
    static func fontSize(for text: String, room: CGFloat) -> CGFloat {
        let width = textWidth(text, size: size)
        // A little slack: the screen's text and this measure may differ by
        // a fraction of a point.
        let usable = room * 0.98
        guard room > 0, width > usable else { return size }
        return max(minimumSize, (size * usable / width).rounded(.down))
    }

    /// One size for all of a song's lines: the one its longest line needs.
    static func songSize(for texts: [String], room: CGFloat) -> CGFloat {
        texts.map { fontSize(for: $0, room: room) }.min() ?? size
    }

    static func textWidth(_ text: String, size: CGFloat) -> CGFloat {
        (text as NSString).size(withAttributes: [.font: font(ofSize: size)]).width
    }

    static func lineHeight(_ size: CGFloat) -> CGFloat {
        font(ofSize: size).lineHeight.rounded(.up)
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

/// The resting screen's lyrics as one column of a song's lines, all at one
/// size, seen through a window a few lines tall (three for timed lyrics,
/// four for pages) that fades at its edges.
/// The column scrolls (the user: "like a scrolling, not a scalling
/// thing"): a line moving on moves it up by exactly that line's height.
struct LyricsColumn: Equatable {
    let size: CGFloat
    /// Each line's height: one line, or two for a line too long even at the
    /// smallest size.
    let rowHeights: [CGFloat]
    let spacing: CGFloat
    /// The lines the window holds.
    let rows: Int

    init(texts: [String], room: CGFloat, rows: Int = 3) {
        let size = LyricLineFit.songSize(for: texts, room: room)
        let lineHeight = LyricLineFit.lineHeight(size)
        self.size = size
        rowHeights = texts.map {
            CGFloat(LyricLineFit.lineCount($0, size: size, room: room)) * lineHeight
        }
        spacing = Self.spacing(for: size)
        self.rows = rows
    }

    static func spacing(for size: CGFloat) -> CGFloat { (size * 0.25).rounded() }

    /// The faded band at the top and the bottom, where lines come and go.
    static func edge(for size: CGFloat) -> CGFloat {
        (LyricLineFit.lineHeight(size) * 0.6).rounded()
    }

    /// The window's height: its lines and their edges.
    static func height(for size: CGFloat, rows: Int = 3) -> CGFloat {
        CGFloat(rows) * LyricLineFit.lineHeight(size)
            + CGFloat(rows - 1) * spacing(for: size) + 2 * edge(for: size)
    }

    var height: CGFloat { Self.height(for: size, rows: rows) }
    var edge: CGFloat { Self.edge(for: size) }
    private var pitch: CGFloat { LyricLineFit.lineHeight(size) + spacing }

    /// Where the sung line's top stands in the window, or a page's first
    /// line: under the line before it, the second of the window.
    var middleSlot: CGFloat { edge + pitch }

    /// The top of line `index` in the column.
    func top(of index: Int) -> CGFloat {
        rowHeights.prefix(max(0, index)).reduce(0) { $0 + $1 + spacing }
    }

    /// How far down the column is drawn so line `index` stands at `slot`.
    func offset(showing index: Int, at slot: CGFloat) -> CGFloat {
        slot - top(of: index)
    }
}

/// Lyrics without times on the resting screen: a page of a line or two
/// at a time, never across verses, the next page every few seconds and the
/// first again after the last. Its lines are all as bright: nothing
/// pretends to follow the singing. The line before the page and the one
/// after it show dimmed around it, as around a timed line (the user: "also
/// display previous and next verse").
enum PlainLyricsPages {
    /// Lines a page holds.
    static let linesPerPage = 2
    /// The window's lines: the page's, and the one before and after it.
    static let windowRows = linesPerPage + 2

    /// How bright line `index` is while the lines `page` show: fully, the
    /// line just before or after them dimmed, the others out of sight.
    static func opacity(of index: Int, page: Range<Int>) -> Double {
        if page.contains(index) { return 1 }
        return index == page.lowerBound - 1 || index == page.upperBound ? LyricsWindow.dim : 0
    }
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

    /// How many times the pages went round by then: from the last page
    /// the first comes back with a fade, not a scroll all the way back.
    static func round(at elapsed: TimeInterval, count: Int) -> Int {
        guard count > 0, elapsed.isFinite else { return 0 }
        return Int(max(0, elapsed) / interval) / count
    }

    /// The first line of each page in the pages' lines, one after another.
    static func firstLines(of pages: [[String]]) -> [Int] {
        var start = 0
        return pages.map { page in
            defer { start += page.count }
            return start
        }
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
