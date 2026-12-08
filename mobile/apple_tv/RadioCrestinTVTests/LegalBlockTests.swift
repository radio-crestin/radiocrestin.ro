import XCTest
@testable import RadioCrestinTV

/// The terms and the privacy policy read on the TV: the page's own text,
/// never the code in its head.
final class LegalBlockTests: XCTestCase {
    private let page = """
        <html><head>
        <link rel="canonical" href="https://www.radiocrestin.ro/privacy-policy/">
        <link rel="icon" href="/favicon/favicon.ico">
        <script>window.dataLayer = window.dataLayer || [];</script>
        <style>p { color: red; }</style>
        </head><body>
        <header><p>Meniu</p></header>
        <main><h1>Politica de confidențialitate</h1>
        <p>Ultima actualizare: 16 iulie 2026</p>
        <h2>Cine suntem</h2>
        <p>Radio Crestin &amp; prietenii</p>
        <ul><li>Prin email: contact@radiocrestin.ro</li></ul>
        </main>
        <footer><p>© Radio Crestin</p></footer>
        <script>console.log("<li>not text</li>")</script>
        </body></html>
        """

    func test_reads_only_the_pages_text_never_its_code() {
        let blocks = LegalBlock.parse(html: page)

        XCTAssertEqual(blocks.map(\.text), [
            "Ultima actualizare: 16 iulie 2026",
            "Cine suntem",
            "Radio Crestin & prietenii",
            "• Prin email: contact@radiocrestin.ro",
        ])
        XCTAssertEqual(blocks.map(\.isHeading), [false, true, false, false])
    }

    func test_a_page_without_main_still_reads_without_its_scripts() {
        let blocks = LegalBlock.parse(html: """
            <head><link rel="icon" href="/x.ico"><script>var a = "<p>no</p>";</script></head>
            <body><p>Text</p></body>
            """)

        XCTAssertEqual(blocks.map(\.text), ["Text"])
    }
}
