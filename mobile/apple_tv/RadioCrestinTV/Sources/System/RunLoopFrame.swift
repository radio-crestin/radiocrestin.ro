import Foundation

/// Runs work on the main thread once the frame it is building is on its
/// way to the screen.
///
/// The main run loop commits a frame (Core Animation's transaction, with
/// SwiftUI's update before it) as it is about to wait for the next event:
/// its `beforeWaiting` observers run SwiftUI (order 0), UIKit's before-commit
/// handler (1999000), the commit (2000000) and UIKit's after-commit handler
/// (2001000), as the run loop of the tvOS 27 simulator lists them. Work
/// scheduled here runs after all of them. A `Task` or a main-queue block
/// would not: the run loop serves the main queue before it lets the frame
/// commit, so work queued at a press delays the frame that shows it.
enum RunLoopFrame {
    /// After UIKit's after-commit handler.
    private static let afterCommitOrder: CFIndex = 2_002_000

    /// Runs `work` once, right after the next frame commit.
    static func afterCommit(_ work: @escaping @MainActor () -> Void) {
        let observer = CFRunLoopObserverCreateWithHandler(
            kCFAllocatorDefault,
            CFRunLoopActivity.beforeWaiting.rawValue,
            false,
            afterCommitOrder
        ) { _, _ in
            MainActor.assumeIsolated(work)
        }
        CFRunLoopAddObserver(CFRunLoopGetMain(), observer, .commonModes)
    }
}
