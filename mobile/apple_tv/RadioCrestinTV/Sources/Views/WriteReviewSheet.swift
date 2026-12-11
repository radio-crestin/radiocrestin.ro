import SwiftUI

/// The form to review a station, over its reviews (`StationReviewsSheet`):
/// 1 to 5 stars, a press on one with the remote; a message, optional, typed
/// on the TV's keyboard; "Trimite recenzia" beside "Anulează". Once sent it
/// thanks the listener and ends with "Gata"; an error says what went wrong
/// and the form stays, to try again. It opens on the stars.
struct WriteReviewSheet: View {
    @ObservedObject var model: StationReviewsModel
    @Binding var stars: Int
    @Binding var message: String
    let onClose: () -> Void

    private enum Field: Hashable {
        case star(Int)
        case message
        case send
    }

    @FocusState private var focused: Field?

    var body: some View {
        ZStack {
            Color.black.opacity(0.85).ignoresSafeArea()
            VStack(alignment: .leading, spacing: Theme.Spacing.xl) {
                VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
                    Text(model.sending == .sent ? "Recenzie trimisă" : "Adaugă o recenzie")
                        .font(.system(size: 44, weight: .heavy))
                        .accessibilityAddTraits(.isHeader)
                    Text(model.stationTitle)
                        .font(.system(size: 26))
                        .foregroundStyle(Theme.textSecondary)
                }
                if model.sending == .sent {
                    thanks
                } else {
                    form
                }
            }
            .padding(56)
            .frame(width: 1120, alignment: .leading)
            .background(Theme.surface, in: RoundedRectangle(cornerRadius: 28, style: .continuous))
            .compositingGroup()
            .shadow(radius: 40)
        }
        .onExitCommand(perform: onClose)
        .defaultFocus($focused, .star(max(stars, 1)))
    }

    // MARK: - The form

    private var form: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.xl) {
            VStack(alignment: .leading, spacing: Theme.Spacing.md) {
                label("Evaluarea ta")
                HStack(spacing: Theme.Spacing.md) {
                    ForEach(1...5, id: \.self) { value in
                        StarButton(
                            value: value,
                            look: StarLook.of(value, chosen: stars, focused: focusedStar),
                            isChosen: value == stars
                        ) { stars = value }
                        .focused($focused, equals: .star(value))
                    }
                }
                Text(StarLook.caption(chosen: stars))
                    .font(.system(size: 24))
                    .foregroundStyle(Theme.textSecondary)
                    .animation(.easeInOut(duration: 0.2), value: stars)
            }
            VStack(alignment: .leading, spacing: Theme.Spacing.md) {
                label("Mesaj (opțional)")
                // One line, as tvOS draws its fields (grown to more lines it
                // was a tall pill with the text in its middle); the keyboard's
                // own screen shows the whole message while it is typed.
                TextField("Spune-ne părerea ta despre acest radio…", text: $message)
                    .font(.system(size: 28))
                    .focused($focused, equals: .message)
                    .onChange(of: message) { _, text in
                        if text.count > StationReviewsModel.messageLimit {
                            message = String(text.prefix(StationReviewsModel.messageLimit))
                        }
                    }
                Text("Recenziile vor fi vizibile tuturor utilizatorilor aplicației. "
                    + "O recenzie nouă o înlocuiește pe cea trimisă înainte pentru acest post.")
                    .font(.system(size: 21))
                    .foregroundStyle(Theme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            VStack(alignment: .leading, spacing: Theme.Spacing.md) {
                HStack(spacing: Theme.Spacing.md) {
                    sendButton
                    DoneButton(title: "Anulează", action: onClose)
                }
                Text(failure ?? " ")
                    .font(.system(size: 24, weight: .medium))
                    .foregroundStyle(Color.yellow)
                    .lineLimit(2)
                    // Held whether it says something or not: nothing moves.
                    .frame(height: 64, alignment: .topLeading)
                    .animation(.easeInOut(duration: 0.25), value: failure)
            }
        }
    }

    private var sendButton: some View {
        let isSending = model.sending == .sending
        return Button {
            Task { await model.send(stars: stars, message: message) }
        } label: {
            HStack(spacing: 14) {
                if isSending {
                    ProgressView()
                } else {
                    Image(systemName: "paperplane.fill")
                }
                Text(isSending ? "Se trimite…" : "Trimite recenzia")
            }
            .font(.system(size: 28, weight: .semibold))
            .padding(.horizontal, Theme.Spacing.sm)
        }
        .buttonStyle(.bordered)
        .buttonBorderShape(.capsule)
        // Until a star is chosen there is nothing to send. Not disabled
        // while it sends: the focus would leave it for "Anulează", which a
        // second press would then close the form with (`send` takes one
        // review at a time).
        .disabled(stars == 0)
        .focused($focused, equals: .send)
    }

    private var failure: String? {
        if case .failed(let text) = model.sending { return text }
        return nil
    }

    private var focusedStar: Int? {
        if case .star(let value) = focused { return value }
        return nil
    }

    private func label(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 24, weight: .semibold))
            .foregroundStyle(Theme.textSecondary)
    }

    // MARK: - Sent

    /// Reviews show as soon as they are sent (the API keeps them verified
    /// unless an admin hides one): the listener finds theirs first in the
    /// list behind.
    private var thanks: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            HStack(alignment: .center, spacing: Theme.Spacing.lg) {
                Image(systemName: "checkmark.circle.fill")
                    .font(.system(size: 64))
                    .foregroundStyle(.green)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Theme.Spacing.xs) {
                    Text("Mulțumim pentru recenzia ta!")
                        .font(.system(size: 34, weight: .bold))
                    Text("Se vede de acum în lista de recenzii a postului.")
                        .font(.system(size: 24))
                        .foregroundStyle(Theme.textSecondary)
                }
            }
            if let own = model.ownReview {
                VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
                    RatingStars(rating: Double(own.stars), count: 0, size: 34, showCount: false)
                    if !own.message.isEmpty {
                        Text("„\(own.message)”")
                            .font(.system(size: 26))
                            .foregroundStyle(Theme.textSecondary)
                            .lineLimit(4)
                    }
                }
            }
            DoneButton(isOnlyControl: true, action: onClose)
                .padding(.top, Theme.Spacing.sm)
        }
    }
}

/// How a star of the form looks: lit up to the stars chosen; while none
/// is, up to the one in focus, faintly, as the website's stars light under
/// the mouse.
enum StarLook: Equatable {
    case lit, preview, off

    static func of(_ value: Int, chosen: Int, focused: Int?) -> StarLook {
        if chosen > 0 { return value <= chosen ? .lit : .off }
        if let focused, value <= focused { return .preview }
        return .off
    }

    /// The website's words.
    static func caption(chosen: Int) -> String {
        chosen > 0 ? "\(chosen) din 5 stele" : "Selectează o evaluare"
    }
}

/// One of the form's five stars: a press gives the station that many.
private struct StarButton: View {
    let value: Int
    let look: StarLook
    let isChosen: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: look == .off ? "star" : "star.fill")
                .font(.system(size: 56, weight: .semibold))
                .foregroundStyle(look == .off ? Theme.textTertiary : Color.yellow)
                .opacity(look == .preview ? 0.5 : 1)
        }
        .buttonStyle(StarStyle())
        .accessibilityLabel(RomanianCount.phrase(value, one: "stea", many: "stele"))
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }

    /// A soft disc behind the star in focus, which lifts, as the corner's
    /// round buttons do; no platter at rest.
    private struct StarStyle: ButtonStyle {
        func makeBody(configuration: Configuration) -> some View {
            Face(configuration: configuration)
        }

        private struct Face: View {
            let configuration: Configuration
            @Environment(\.isFocused) private var isFocused

            var body: some View {
                configuration.label
                    .frame(width: 100, height: 100)
                    .background(Circle().fill(Color.white.opacity(isFocused ? 0.22 : 0)))
                    .scaleEffect(configuration.isPressed ? 0.92 : (isFocused ? 1.15 : 1))
                    .animation(.snappy(duration: 0.18), value: isFocused)
                    .animation(.snappy(duration: 0.12), value: configuration.isPressed)
            }
        }
    }
}
