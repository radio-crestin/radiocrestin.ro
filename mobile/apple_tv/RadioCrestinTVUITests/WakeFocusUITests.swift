import XCTest

/// The remote on the running app: the playing screen rests, a press wakes
/// it, and Right goes on from play to the station after (the user: "after
/// i wake up and i just press the right button, it goes to the first item,
/// that's a bug").
final class WakeFocusUITests: XCTestCase {
    private let remote = XCUIRemote.shared
    private var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
        // A radio station, played and resting on its playing screen: one the
        // Apple TV may show (`shownOnAppleTV`), or the link opens nothing.
        app.launchArguments = ["-openStation", "rve-bucuresti"]
        app.launch()
    }

    func test_right_after_a_click_wakes_the_screen_goes_to_the_next_station() {
        restThenWake(with: .select)
        remote.press(.right)
        XCTAssertEqual(focusedLabel(), "Postul următor")
    }

    func test_right_after_a_right_wakes_the_screen_goes_to_the_next_station() {
        restThenWake(with: .right)
        remote.press(.right)
        XCTAssertEqual(focusedLabel(), "Postul următor")
    }

    /// Right pressed soon after the waking click, as the user does: it went
    /// to the first button, the focus having slipped onto the resting
    /// screen's catcher while it faded out.
    func test_right_soon_after_the_wake() {
        sleep(12)
        var seen: [String] = []
        // Sooner, the press is the waking one's echo, which the screen
        // swallows (`ActivityMonitor.swallowsUntil`): play keeps the focus.
        for gap in [0.45, 0.7, 1.0, 1.5] {
            remote.press(.select)
            usleep(useconds_t(gap * 1_000_000))
            remote.press(.right)
            usleep(800_000)
            seen.append("\(gap): \(focusedLabel())")
            // Rest again before the next try.
            sleep(8)
        }
        print("WAKEFOCUS soon: \(seen)")
        XCTAssertTrue(seen.allSatisfy { $0.hasSuffix("Postul următor") }, "\(seen)")
    }

    /// The rest started from the list, the page not shown: the wake shows
    /// the station's page.
    func test_right_after_waking_a_rest_from_the_list() {
        sleep(3)
        remote.press(.menu)
        sleep(2)
        print("WAKEFOCUS on the list: \(focusedLabel())")
        sleep(75)
        remote.press(.select)
        sleep(2)
        let woke = focusedLabel()
        remote.press(.right)
        sleep(1)
        let after = focusedLabel()
        print("WAKEFOCUS list wake: \(woke) -> \(after)")
        XCTAssertEqual(after, "Postul următor")
    }

    func test_a_wake_puts_play_in_focus() {
        restThenWake(with: .select)
        XCTAssertTrue(["Pauză", "Reia", "Redă"].contains(focusedLabel()),
                      "play in focus, was \(focusedLabel())")
    }

    // MARK: - Helpers

    /// Waits for the playing screen to rest (its clock shows), then wakes
    /// it with `button` and waits for the wake to settle.
    private func restThenWake(with button: XCUIRemote.Button) {
        sleep(12)
        remote.press(button)
        sleep(2)
    }

    private func focusedLabel() -> String {
        let focused = app.descendants(matching: .any)
            .element(matching: NSPredicate(format: "hasFocus == true"))
        guard focused.waitForExistence(timeout: 3) else { return "<nothing>" }
        let label = focused.label
        attach("focused: \(label) [\(focused.elementType.rawValue)] \(focused.identifier)")
        return label
    }

    private func attach(_ text: String) {
        let screenshot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        screenshot.lifetime = .keepAlways
        add(screenshot)
        print("WAKEFOCUS \(text)")
    }
}
