import SwiftUI

/// A station's reviews, opened from "Recenzii" in the menu under Settings
/// on its page (the user: "allow the user to see the reviews in settings
/// or to give a review to the station too"). On the left its rating,
/// "Scrie o recenzie" and "Gata"; on the right what listeners wrote, newest
/// first, as the website lists them, a row in focus at a time so the remote
/// scrolls them. It opens on the first review. "Scrie o recenzie" opens the
/// form over it (`WriteReviewSheet`), which stacks on it.
struct StationReviewsSheet: View {
    @StateObject private var model: StationReviewsModel
    let onClose: () -> Void

    @State private var isWriting = false
    /// The form's stars and words, kept when it closes unsent, and after a
    /// send, so a second review starts from the first.
    @State private var draftStars = 0
    @State private var draftMessage = ""
    @FocusState private var focused: Focus?
    /// The listener moved the focus while the list loaded: it stays there.
    @State private var movedWhileLoading = false

    enum Focus: Hashable {
        case loading, retry, write
        case review(Int)
    }

    init(station: Station, onClose: @escaping () -> Void) {
        _model = StateObject(wrappedValue: StationReviewsModel(station: station))
        self.onClose = onClose
    }

    var body: some View {
        ZStack {
            Theme.background.opacity(0.96).ignoresSafeArea()
            // Each column a focus section down the whole screen: Left from a
            // review far down the list reaches the buttons at the top, and
            // Right from them a review.
            HStack(alignment: .top, spacing: 80) {
                side
                    .frame(maxHeight: .infinity, alignment: .top)
                    .focusSection()
                content
                    .frame(width: 1040, alignment: .topLeading)
                    .frame(maxHeight: .infinity, alignment: .top)
                    .focusSection()
            }
            .padding(.horizontal, Theme.Spacing.xxl)
            .padding(.top, 70)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .onExitCommand(perform: onClose)
        // While the list loads, its placeholder holds the focus, which goes
        // on to the first review once they come (`listCame`).
        .defaultFocus($focused, .loading)
        .task {
            #if DEBUG
            openFormForScreenshot()
            #endif
            await model.load()
        }
        .onChange(of: model.listing) { _, _ in listCame() }
        .onChange(of: focused) { old, new in
            if old == .loading, new != nil, model.listing == .loading { movedWhileLoading = true }
        }
        .fullScreenCover(isPresented: $isWriting, onDismiss: formClosed) {
            WriteReviewSheet(
                model: model,
                stars: $draftStars,
                message: $draftMessage,
                onClose: { isWriting = false }
            )
            .presentationBackground(.clear)
        }
    }

    // MARK: - The left side

    private var side: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.xl) {
            VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
                Text("Recenzii")
                    .font(.system(size: 48, weight: .heavy))
                    .accessibilityAddTraits(.isHeader)
                Text(model.stationTitle)
                    .font(.system(size: 28))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(2)
            }
            RatingSummary(rating: model.rating)
            HStack(spacing: Theme.Spacing.md) {
                Button(action: openForm) {
                    Label("Scrie o recenzie", systemImage: "square.and.pencil")
                        .font(.system(size: 28, weight: .semibold))
                        .padding(.horizontal, Theme.Spacing.sm)
                }
                .buttonStyle(.bordered)
                .buttonBorderShape(.capsule)
                .focused($focused, equals: .write)
                DoneButton(action: onClose)
            }
            .padding(.top, Theme.Spacing.sm)
        }
        .frame(width: 600, alignment: .leading)
    }

    // MARK: - The reviews

    @ViewBuilder
    private var content: some View {
        switch model.listing {
        case .loading:
            loading
        case .failed:
            failed
        case .loaded:
            let reviews = model.reviews ?? []
            if reviews.isEmpty { empty } else { list(reviews) }
        }
    }

    private func list(_ reviews: [StationReview]) -> some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: Theme.Spacing.md) {
                ForEach(reviews) { review in
                    ReviewRow(
                        review: review,
                        isOwn: review.id == model.ownReview?.id,
                        isFocused: focused == .review(review.id)
                    )
                    .focusable()
                    .focused($focused, equals: .review(review.id))
                }
            }
            // Room for the focused row's lift.
            .padding(.vertical, Theme.Spacing.lg)
            .padding(.horizontal, Theme.Spacing.md)
        }
        .scrollClipDisabled()
    }

    /// Where the first review will be, holding the focus meanwhile.
    private var loading: some View {
        HStack(spacing: Theme.Spacing.md) {
            ProgressView()
            Text("Se încarcă recenziile…")
                .font(.system(size: 28))
                .foregroundStyle(Theme.textSecondary)
        }
        .padding(.horizontal, 28)
        .frame(maxWidth: .infinity, minHeight: 110, alignment: .leading)
        .background(ReviewRow.platter(isFocused: false))
        .padding(.vertical, Theme.Spacing.lg)
        .padding(.horizontal, Theme.Spacing.md)
        .focusable()
        .focused($focused, equals: .loading)
    }

    private var failed: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.md) {
            Image(systemName: "wifi.exclamationmark")
                .font(.system(size: 52, weight: .semibold))
                .foregroundStyle(Theme.textSecondary)
                .accessibilityHidden(true)
            Text("Recenziile nu s-au încărcat.")
                .font(.system(size: 32, weight: .semibold))
            Text("Verifică internetul și încearcă din nou.")
                .font(.system(size: 26))
                .foregroundStyle(Theme.textSecondary)
            Button {
                movedWhileLoading = false
                Task { await model.load() }
            } label: {
                Label("Reîncearcă", systemImage: "arrow.clockwise")
                    .font(.system(size: 28, weight: .semibold))
                    .padding(.horizontal, Theme.Spacing.sm)
            }
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .focused($focused, equals: .retry)
            .padding(.top, Theme.Spacing.sm)
        }
        .padding(Theme.Spacing.md)
    }

    /// The website's words.
    private var empty: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.md) {
            Image(systemName: "star.bubble")
                .font(.system(size: 56, weight: .semibold))
                .foregroundStyle(Theme.textSecondary)
                .accessibilityHidden(true)
            Text("Nu există recenzii încă")
                .font(.system(size: 32, weight: .semibold))
            Text("Fii primul care lasă o recenzie despre acest radio.")
                .font(.system(size: 26))
                .foregroundStyle(Theme.textSecondary)
        }
        .padding(Theme.Spacing.md)
    }

    // MARK: - Focus

    /// The list came, or did not: the focus leaves the placeholder for the
    /// first review, "Reîncearcă", or with no review "Scrie o recenzie",
    /// unless the listener moved it meanwhile.
    private func listCame() {
        guard !movedWhileLoading, !isWriting else { return }
        switch model.listing {
        case .loading:
            // Loading again: from "Reîncearcă", which goes.
            focused = .loading
        case .failed:
            focused = .retry
        case .loaded:
            focused = model.reviews?.first.map { .review($0.id) } ?? .write
        }
    }

    private func openForm() {
        model.startWriting()
        isWriting = true
    }

    /// Back from the form: on the review just sent, first in the list, or
    /// on "Scrie o recenzie". A list that had not loaded loads again, to
    /// show the review sent.
    private func formClosed() {
        if model.sending == .sent, let own = model.ownReview {
            if model.listing == .failed {
                Task { await model.load() }
            } else {
                focused = .review(own.id)
            }
        } else {
            focused = .write
        }
    }

    #if DEBUG
    /// `-reviewStars <0-5>` (and `-reviewMessage <text>`): the form opens
    /// over the list with them, for a screenshot. Never sent.
    private func openFormForScreenshot() {
        guard let stars = DebugLaunch.reviewStars else { return }
        draftStars = stars
        draftMessage = DebugLaunch.reviewMessage ?? ""
        Task {
            // Once this sheet is up: one presentation at a time.
            try? await Task.sleep(for: .seconds(1.5))
            openForm()
        }
    }
    #endif
}

/// The station's average, its stars and how many reviews it has: the
/// list's figures once it came, else the catalog's.
private struct RatingSummary: View {
    let rating: StationReviewsModel.Rating

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
            if rating.count > 0 {
                HStack(alignment: .center, spacing: Theme.Spacing.lg) {
                    Text(ReviewFormat.average(rating.average))
                        .font(.system(size: 96, weight: .heavy))
                        .monospacedDigit()
                    RatingStars(rating: rating.average, count: 0, size: 34, showCount: false)
                }
            }
            Text(ReviewFormat.count(rating.count))
                .font(.system(size: 26))
                .foregroundStyle(Theme.textSecondary)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(rating.count > 0
            ? RatingStars(rating: rating.average, count: rating.count).accessibilityDescription
            : ReviewFormat.count(0))
        .animation(.easeInOut(duration: 0.25), value: rating)
    }
}

/// A review: its stars, its date on the right, and its words under them; a
/// song liked or not with the hand of the player's buttons. The listener's
/// own says so. It lights up in focus, as the system's rows do.
private struct ReviewRow: View {
    let review: StationReview
    let isOwn: Bool
    let isFocused: Bool

    var body: some View {
        let words = ReviewWords(review.message)
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: Theme.Spacing.md) {
                RatingStars(rating: Double(review.stars), count: 0, size: 26, showCount: false)
                if isOwn {
                    Text("Recenzia ta")
                        .font(.system(size: 20, weight: .bold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 5)
                        .background(Theme.primary, in: Capsule())
                }
                Spacer(minLength: Theme.Spacing.md)
                Text(ReviewFormat.date(review.createdAt))
                    .font(.system(size: 22))
                    .foregroundStyle(Theme.textSecondary)
            }
            if let line = words.line {
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    if let hand = Self.hand(words) {
                        Image(systemName: hand)
                            .font(.system(size: 24, weight: .semibold))
                            .foregroundStyle(Theme.textSecondary)
                    }
                    Text(line)
                        .font(.system(size: 28))
                        .foregroundStyle(Self.isOwnWords(words) ? Theme.textPrimary : Theme.textSecondary)
                        .lineLimit(10)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(.horizontal, 28)
        .padding(.vertical, 22)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Self.platter(isFocused: isFocused))
        .scaleEffect(isFocused ? 1.02 : 1)
        .shadow(color: .black.opacity(isFocused ? 0.35 : 0), radius: 18, y: 10)
        .animation(.easeInOut(duration: 0.18), value: isFocused)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(ReviewFormat.spoken(review, words: words, isOwn: isOwn))
    }

    static func platter(isFocused: Bool) -> some View {
        RoundedRectangle(cornerRadius: 20, style: .continuous)
            .fill(Color.white.opacity(isFocused ? 0.2 : 0.07))
    }

    private static func hand(_ words: ReviewWords) -> String? {
        switch words {
        case .likedSong: return "hand.thumbsup.fill"
        case .dislikedSong: return "hand.thumbsdown.fill"
        case .none, .text: return nil
        }
    }

    /// The listener's own words in white; a like, in the secondary colour.
    private static func isOwnWords(_ words: ReviewWords) -> Bool {
        if case .text = words { return true }
        return false
    }
}

/// How the reviews' figures read, in Romanian.
enum ReviewFormat {
    /// "4,1".
    static func average(_ average: Double) -> String {
        average.formatted(.number.precision(.fractionLength(1)).locale(Locale(identifier: "ro")))
    }

    /// "47 de recenzii", "o recenzie" as the website says it, or none yet.
    static func count(_ count: Int) -> String {
        switch count {
        case 0: return "Nicio recenzie încă"
        case 1: return "o recenzie"
        default: return RomanianCount.phrase(count, one: "recenzie", many: "recenzii")
        }
    }

    /// "11 decembrie 2026", the day in Romania, as the website dates them.
    static func date(_ date: Date) -> String {
        dateFormatter.string(from: date)
    }

    /// "5 stele, 11 decembrie 2026, Amin!", "Recenzia ta" first when it is.
    static func spoken(_ review: StationReview, words: ReviewWords, isOwn: Bool) -> String {
        [
            isOwn ? "Recenzia ta" : nil,
            RomanianCount.phrase(review.stars, one: "stea", many: "stele"),
            date(review.createdAt),
            words.line,
        ]
        .compactMap { $0 }
        .joined(separator: ", ")
    }

    private static let dateFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "ro_RO")
        formatter.timeZone = TimeZone(identifier: "Europe/Bucharest")
        formatter.dateStyle = .long
        formatter.timeStyle = .none
        return formatter
    }()
}

/// "Recenzii" in the menu under Settings on a station's page, its average
/// on the right.
struct StationReviewsMenuRow: View {
    let station: Station
    let action: () -> Void

    var body: some View {
        CornerMenuRow(icon: "star.bubble", title: "Recenzii",
                      detail: Self.detail(station), action: action)
    }

    /// "★ 4,1", or nothing before the first review.
    static func detail(_ station: Station) -> String? {
        guard station.reviewCount > 0 else { return nil }
        return "★ \(ReviewFormat.average(station.averageRating))"
    }
}

extension View {
    /// The reviews of `station` over the page while `isPresented`.
    func stationReviewsCover(isPresented: Binding<Bool>, station: Station?) -> some View {
        modifier(StationReviewsCover(isPresented: isPresented, station: station))
    }
}

private struct StationReviewsCover: ViewModifier {
    @Binding var isPresented: Bool
    let station: Station?

    #if DEBUG
    @State private var openedForScreenshot = false
    #endif

    func body(content: Content) -> some View {
        content
            .fullScreenCover(isPresented: $isPresented) {
                if let station {
                    StationReviewsSheet(station: station, onClose: { isPresented = false })
                        .presentationBackground(.clear)
                }
            }
            #if DEBUG
            // `-openReviews 1` with `-openStation <slug>`: the station's
            // reviews open over its page, for a screenshot.
            .task(id: station?.slug) {
                guard DebugLaunch.opensReviews, station != nil, !openedForScreenshot
                else { return }
                // Once the page settled on the station asked for.
                try? await Task.sleep(for: .seconds(3))
                guard !Task.isCancelled else { return }
                openedForScreenshot = true
                isPresented = true
            }
            #endif
    }
}
