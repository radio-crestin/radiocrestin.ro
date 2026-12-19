#if DEBUG
import Foundation

/// Lyrics for every song in a debug build launched with
/// `-lyricsFixture synced` or `-lyricsFixture plain`, to try the lyrics
/// screen before the API has any: Psalm 23 (Cornilescu, public domain),
/// sung four seconds a line, over and over.
enum LyricsFixture {
    static var mode: String? {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: "-lyricsFixture"),
              arguments.indices.contains(index + 1)
        else { return nil }
        return arguments[index + 1]
    }

    static var isOn: Bool { mode != nil }

    static var lyrics: SongLyrics? {
        switch mode {
        case "synced": SongLyrics(lyrics: plain, synced: synced)
        case "plain": SongLyrics(lyrics: plain, synced: nil)
        default: nil
        }
    }

    private static let verses = [
        [
            "Domnul este Păstorul meu:", "nu voi duce lipsă de nimic.",
            "El mă paște în pășuni verzi", "și mă duce la ape de odihnă;",
            "îmi înviorează sufletul", "și mă povățuiește pe cărări drepte,",
            "din pricina Numelui Său.",
        ],
        [
            "Chiar dacă ar fi să umblu", "prin valea umbrei morții,",
            "nu mă tem de niciun rău,", "căci Tu ești cu mine.",
            "Toiagul și nuiaua Ta mă mângâie.",
        ],
        [
            "Tu îmi întinzi masa", "în fața potrivnicilor mei;",
            "îmi ungi capul cu untdelemn", "și paharul meu este plin de dă peste el.",
        ],
        [
            "Da, fericirea și îndurarea", "mă vor însoți în toate zilele vieții mele",
            "și voi locui în Casa Domnului", "până la sfârșitul zilelor mele.",
        ],
    ]

    private static var plain: String {
        verses.map { $0.joined(separator: "\n") }.joined(separator: "\n\n")
    }

    /// Sixty rounds of the psalm (an hour and a half) from 8 s, a line every 4 s and a pause of 4 s
    /// between verses: longer than any song.
    private static var synced: [LyricLine] {
        var lines: [LyricLine] = []
        var time: TimeInterval = 8
        for _ in 0..<60 {
            for verse in verses {
                for text in verse {
                    lines.append(LyricLine(time: time, text: text))
                    time += 4
                }
                lines.append(LyricLine(time: time, text: ""))
                time += 4
            }
        }
        return lines
    }
}
#endif
