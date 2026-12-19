import SwiftUI

/// A page of the website (the terms, the privacy policy) read on the TV:
/// its text, fetched from the page itself so it says what the site says,
/// one paragraph after another with the remote; beside it, a code that
/// opens the page on the phone, and a button that closes it.
struct LegalTextSheet: View {
    let title: String
    let url: URL
    let onClose: () -> Void

    @State private var blocks: [LegalBlock]?
    @State private var failed = false

    var body: some View {
        ZStack {
            Color.black.opacity(0.92).ignoresSafeArea()
            HStack(alignment: .top, spacing: 80) {
                VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
                    Text(title)
                        .font(.system(size: 48, weight: .heavy))
                    content
                }
                .frame(width: 1150, alignment: .leading)
                side
            }
            .padding(.horizontal, Theme.Spacing.xxl)
            .padding(.top, 70)
        }
        .onExitCommand(perform: onClose)
        .task { await load() }
    }

    @ViewBuilder
    private var content: some View {
        if let blocks {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 18) {
                    ForEach(blocks) { LegalBlockView(block: $0) }
                }
                .padding(.vertical, 24)
            }
            .scrollClipDisabled()
        } else if failed {
            Text("Nu am putut încărca textul. Scanează codul ca să-l citești pe telefon.")
                .font(.system(size: 28))
                .foregroundStyle(Theme.textSecondary)
        } else {
            ProgressView()
                .padding(.top, 60)
                .frame(maxWidth: .infinity)
        }
    }

    private var side: some View {
        VStack(spacing: Theme.Spacing.lg) {
            DoneButton(action: onClose)
            QRCodeView(string: url.absoluteString)
                .frame(width: 240, height: 240)
                .padding(Theme.Spacing.md)
                .background(.white, in: RoundedRectangle(cornerRadius: 20))
                .accessibilityLabel("Cod QR pentru \(title)")
            Text("Citește pe telefon")
                .font(.system(size: 22, weight: .semibold))
                .foregroundStyle(Theme.textSecondary)
        }
        .frame(width: 300)
        .padding(.top, 90)
    }

    private func load() async {
        do {
            let (data, _) = try await URLSession.shared.data(from: url)
            let parsed = LegalBlock.parse(html: String(decoding: data, as: UTF8.self))
            if parsed.isEmpty { failed = true } else { blocks = parsed }
        } catch {
            failed = true
        }
    }
}

/// A heading or a paragraph of a legal page.
struct LegalBlock: Identifiable, Equatable {
    let id: Int
    let isHeading: Bool
    let text: String

    /// The page's headings, paragraphs and list items, in order, as plain
    /// text; the page's own title (`h1`) is left out, the sheet shows it.
    static func parse(html page: String) -> [LegalBlock] {
        let html = text(of: page)
        // The tag's name ends at a space or `>`: `<li` is not `<link`.
        let pattern = #"<(h2|h3|p|li)(?:\s[^>]*)?>(.*?)</\1>"#
        guard let regex = try? NSRegularExpression(
            pattern: pattern, options: [.dotMatchesLineSeparators, .caseInsensitive]
        ) else { return [] }
        let range = NSRange(html.startIndex..., in: html)
        return regex.matches(in: html, range: range).enumerated().compactMap { index, match in
            guard let tagRange = Range(match.range(at: 1), in: html),
                  let bodyRange = Range(match.range(at: 2), in: html) else { return nil }
            let text = plainText(String(html[bodyRange]))
            guard !text.isEmpty else { return nil }
            let tag = html[tagRange].lowercased()
            return LegalBlock(
                id: index,
                isHeading: tag.hasPrefix("h"),
                text: tag == "li" ? "• " + text : text
            )
        }
    }

    /// The page's own text: its `<main>` (the whole page if it has none),
    /// without scripts or styles, so the head's code never shows.
    private static func text(of page: String) -> String {
        let main = page.range(of: #"(?is)<main\b[^>]*>.*</main>"#, options: .regularExpression)
            .map { String(page[$0]) } ?? page
        return main.replacingOccurrences(
            of: #"(?is)<(script|style)\b.*?</\1>"#, with: "", options: .regularExpression)
    }

    private static func plainText(_ fragment: String) -> String {
        var text = fragment.replacingOccurrences(
            of: "<[^>]+>", with: "", options: .regularExpression)
        for (entity, character) in [("&amp;", "&"), ("&nbsp;", " "), ("&quot;", "\""),
                                    ("&#39;", "'"), ("&lt;", "<"), ("&gt;", ">")] {
            text = text.replacingOccurrences(of: entity, with: character)
        }
        return text
            .replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression)
            .trimmingCharacters(in: .whitespaces)
    }
}

/// One block, which the focus moves through: the one in focus bright, the
/// others dimmed, so the eye keeps its place as the text scrolls.
private struct LegalBlockView: View {
    let block: LegalBlock
    @FocusState private var isFocused: Bool

    var body: some View {
        Text(block.text)
            .font(block.isHeading
                  ? .system(size: 34, weight: .bold)
                  : .system(size: 28))
            .lineSpacing(6)
            .foregroundStyle(.white.opacity(isFocused ? 1 : 0.55))
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, block.isHeading ? 18 : 0)
            .focusable()
            .focused($isFocused)
            .animation(.easeOut(duration: 0.2), value: isFocused)
    }
}
