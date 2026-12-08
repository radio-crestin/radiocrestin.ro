import Foundation

/// Runs work on the main thread around the frame it is building.
///
/// The main run loop builds a frame as it is about to wait for the next
/// event: its `beforeWaiting` observers run SwiftUI's update (order 0),
/// UIKit's before-commit handler (1999000), Core Animation's commit
/// (2000000) and UIKit's after-commit handler (2001000), as the run loop of
/// the tvOS 26.5 simulator lists them. A `Task` or a main-queue block runs
/// before all of them: the run loop serves the main queue before it lets
/// the frame commit, so work queued at a press delays the frame that shows
/// it.
enum RunLoopFrame {
    /// Before SwiftUI's update.
    private static let beforeUpdateOrder: CFIndex = -1
    /// After UIKit's after-commit handler.
    private static let afterCommitOrder: CFIndex = 2_002_000

    /// Runs `work` once, as the next frame starts its update: the main
    /// thread is done with what came before it.
    static func beforeUpdate(_ work: @escaping @MainActor () -> Void) {
        observeOnce(order: beforeUpdateOrder, work)
    }

    /// Runs `work` once, right after the next frame commit: the frame is
    /// on its way to the screen, and `work` no longer delays it.
    static func afterCommit(_ work: @escaping @MainActor () -> Void) {
        observeOnce(order: afterCommitOrder, work)
    }

    private static func observeOnce(
        order: CFIndex, _ work: @escaping @MainActor () -> Void
    ) {
        let observer = CFRunLoopObserverCreateWithHandler(
            kCFAllocatorDefault,
            CFRunLoopActivity.beforeWaiting.rawValue,
            false,
            order
        ) { _, _ in
            MainActor.assumeIsolated(work)
        }
        CFRunLoopAddObserver(CFRunLoopGetMain(), observer, .commonModes)
    }
}
