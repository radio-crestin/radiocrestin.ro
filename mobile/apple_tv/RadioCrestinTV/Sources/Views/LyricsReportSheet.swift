import SwiftUI

/// Where a report of wrong lyrics stands in its sheet.
enum LyricsReportStep: Equatable {
    /// The reasons to pick from.
    case choosing
    case sending(LyricsReportReason)
    case sent
    /// The API did not take it: "Încearcă din nou" sends `reason` again.
    case failed(LyricsReportReason)
    /// "Încearcă din nou" sends it again, its button spinning.
    case retrying(LyricsReportReason)

    var isRetrying: Bool {
        if case .retrying = self { return true }
        return false
    }
}

/// The sheet's report: a pick sends it, once; a failure waits for a retry.
@MainActor
final class LyricsReportFlow: ObservableObject {
    @Published private(set) var step: LyricsReportStep = .choosing

    let song: LyricsReportSong
    private let service: LyricsReportService

    init(song: LyricsReportSong, service: LyricsReportService = LyricsReportService()) {
        self.song = song
        self.service = service
    }

    /// Sends the report with `reason`; nothing once one is on its way or
    /// went.
    func send(_ reason: LyricsReportReason) async {
        guard step == .choosing else { return }
        step = .sending(reason)
        await finish(reason)
    }

    /// Sends the report that failed again.
    func retry() async {
        guard case let .failed(reason) = step else { return }
        step = .retrying(reason)
        await finish(reason)
    }

    private func finish(_ reason: LyricsReportReason) async {
        step = await service.send(reason, about: song) ? .sent : .failed(reason)
    }
}

/// "Raportează versurile", from the Settings menu of a station's page (the
/// user: "in settings add a button to report bad lyrics and save it in our
/// backend"): the song heard when it opened, and what is wrong with its
/// words, picked with the remote, no typing. A pick sends the report, then
/// thanks the listener, or says it failed, with "Încearcă din nou". It
/// ends with "Gata", as Apple TV's own sheets; Back closes it too.
struct LyricsReportSheet: View {
    @StateObject private var flow: LyricsReportFlow
    let onDismiss: () -> Void

    @FocusState private var focusedReason: LyricsReportReason?
    @FocusState private var retryFocused: Bool

    init(song: LyricsReportSong, onDismiss: @escaping () -> Void) {
        _flow = StateObject(wrappedValue: LyricsReportFlow(song: song))
        self.onDismiss = onDismiss
    }

    private static let width: CGFloat = 760

    var body: some View {
        ZStack {
            Color.black.opacity(0.85).ignoresSafeArea()
            VStack(spacing: Theme.Spacing.lg) {
                heading
                outcome
                    .animation(.easeInOut(duration: 0.25), value: flow.step)
            }
            .frame(width: Self.width)
            .padding(Theme.Spacing.xxl)
            .background(Theme.surface, in: RoundedRectangle(cornerRadius: 28))
            .compositingGroup()
            .shadow(radius: 40)
        }
        .focusSection()
        .onExitCommand(perform: onDismiss)
        #if DEBUG
        .task {
            let reason = DebugLaunch.reportLyrics.flatMap(LyricsReportReason.init(rawValue:))
            if let reason { await flow.send(reason) }
        }
        #endif
    }

    /// What it is about: the song and its artist.
    private var heading: some View {
        VStack(spacing: Theme.Spacing.sm) {
            Image(systemName: "exclamationmark.bubble")
                .font(.system(size: 56, weight: .semibold))
                .foregroundStyle(Theme.primaryBright)
                .accessibilityHidden(true)
            Text("Raportează versurile")
                .font(.system(size: 40, weight: .heavy))
                .foregroundStyle(Theme.textPrimary)
                .accessibilityAddTraits(.isHeader)
            VStack(spacing: Theme.Spacing.xs) {
                Text(flow.song.title)
                    .font(.system(size: 30, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                if !flow.song.artist.isEmpty {
                    Text(flow.song.artist)
                        .font(.system(size: 24))
                        .foregroundStyle(Theme.textSecondary)
                }
            }
            .lineLimit(1)
            .multilineTextAlignment(.center)
            .padding(.top, Theme.Spacing.sm)
        }
    }

    @ViewBuilder
    private var outcome: some View {
        switch flow.step {
        case .choosing, .sending:
            reasons
        case .sent:
            thanks
        case .failed, .retrying:
            failure
        }
    }

    // MARK: - The reasons

    /// The reasons as a tvOS alert's buttons, across the sheet, "Gata"
    /// under them; the first in focus as the sheet opens.
    private var reasons: some View {
        VStack(spacing: Theme.Spacing.md) {
            Text("Ce nu este în regulă?")
                .font(.system(size: 24))
                .foregroundStyle(Theme.textSecondary)
            ForEach(LyricsReportReason.allCases) { reason in
                reasonButton(reason)
            }
            DoneButton(fillsWidth: true, action: onDismiss)
                .padding(.top, Theme.Spacing.md)
        }
        .task {
            // Over the page whose menu row kept the focus, as DoneButton's
            // `isOnlyControl`.
            try? await Task.sleep(for: .milliseconds(50))
            if flow.step == .choosing { focusedReason = LyricsReportReason.allCases.first }
        }
    }

    private func reasonButton(_ reason: LyricsReportReason) -> some View {
        let isSending = flow.step == .sending(reason)
        return Button {
            Task { await flow.send(reason) }
        } label: {
            HStack(spacing: Theme.Spacing.md) {
                Text(reason.title)
                if isSending {
                    ProgressView().scaleEffect(0.7)
                }
            }
            .font(.system(size: 28, weight: .semibold))
            .frame(maxWidth: .infinity)
        }
        .buttonStyle(.bordered)
        .buttonBorderShape(.roundedRectangle(radius: 16))
        .focused($focusedReason, equals: reason)
        // One report at a time; the focus stays on the one sent.
        .disabled(flow.step != .choosing && !isSending)
    }

    // MARK: - After a pick

    private var thanks: some View {
        VStack(spacing: Theme.Spacing.lg) {
            Label("Mulțumim! Vom verifica versurile.", systemImage: "checkmark.circle.fill")
                .font(.system(size: 30, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .multilineTextAlignment(.center)
            DoneButton(fillsWidth: true, isOnlyControl: true, action: onDismiss)
        }
        .padding(.top, Theme.Spacing.md)
    }

    /// What failed and the way to send it again, in place while it goes:
    /// the reasons do not come back under the focus.
    private var failure: some View {
        VStack(spacing: Theme.Spacing.md) {
            Text("Nu am putut trimite sesizarea.")
                .font(.system(size: 26, weight: .medium))
                .foregroundStyle(Color.yellow)
                .multilineTextAlignment(.center)
            Button {
                Task { await flow.retry() }
            } label: {
                HStack(spacing: Theme.Spacing.md) {
                    if flow.step.isRetrying {
                        ProgressView().scaleEffect(0.7)
                    } else {
                        Image(systemName: "arrow.clockwise")
                    }
                    Text("Încearcă din nou")
                }
                .font(.system(size: 28, weight: .semibold))
                .frame(maxWidth: .infinity)
            }
            .buttonStyle(.bordered)
            .buttonBorderShape(.roundedRectangle(radius: 16))
            .focused($retryFocused)
            DoneButton(fillsWidth: true, action: onDismiss)
        }
        .padding(.top, Theme.Spacing.md)
        .task {
            try? await Task.sleep(for: .milliseconds(50))
            retryFocused = true
        }
    }
}
