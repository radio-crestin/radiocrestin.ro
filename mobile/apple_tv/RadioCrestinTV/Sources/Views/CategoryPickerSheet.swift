import SwiftUI

/// Settings' list of the home screen's categories, "Favorite" and
/// "Pentru tine" among them, to pick the ones "Ascunde unele" hides
/// (`HomeDisplay`). A press hides or shows one; "Arată toate" shows them
/// all. A list, as `StationPickerSheet`: no "Gata", Back closes it.
struct CategoryPickerSheet: View {
    /// A category as the list shows it.
    struct Category: Identifiable {
        let key: String
        let title: String
        let stationCount: Int
        var id: String { key }
    }

    @Binding var display: HomeDisplay
    let categories: [Category]
    let onClose: () -> Void

    @FocusState private var focused: String?

    var body: some View {
        ZStack {
            Theme.background.opacity(0.96).ignoresSafeArea()
            HStack(alignment: .top, spacing: 80) {
                side
                list
            }
            .padding(.horizontal, Theme.Spacing.xxl)
            .padding(.top, 70)
        }
        .onExitCommand(perform: onClose)
        .defaultFocus($focused, categories.first?.key)
    }

    private var side: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            Text("Categorii ascunse")
                .font(.system(size: 48, weight: .heavy))
            Text("Apasă pe o categorie ca să n-o mai vezi pe ecranul principal. Posturile ei rămân în celelalte categorii.")
                .font(.system(size: 26))
                .foregroundStyle(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
                // tvOS centres a wrapped line inside a button.
                .multilineTextAlignment(.leading)
            if hidesAll {
                Text("Toate sunt ascunse, așa că se văd toate.")
                    .font(.system(size: 24, weight: .semibold))
                    .foregroundStyle(Theme.recommended)
            }
            Button {
                display.hiddenCategories = []
            } label: {
                Label("Arată toate", systemImage: "arrow.counterclockwise")
                    .font(.system(size: 26, weight: .semibold))
            }
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .disabled(display.hiddenCategories.isEmpty)
            Text("Apasă Înapoi ca să închizi.")
                .font(.system(size: 20))
                .foregroundStyle(Theme.textTertiary)
        }
        .frame(width: 560, alignment: .leading)
    }

    private var list: some View {
        ScrollView {
            LazyVStack(spacing: 10) {
                ForEach(categories) { category in
                    Button {
                        display.hiddenCategories.formSymmetricDifference([category.key])
                    } label: {
                        row(category)
                    }
                    .buttonStyle(.bordered)
                    .buttonBorderShape(.roundedRectangle(radius: 16))
                    .focused($focused, equals: category.key)
                }
            }
            .padding(.vertical, 24)
            .padding(.horizontal, Theme.Spacing.md)
        }
        .scrollClipDisabled()
        .frame(width: 1000)
    }

    private var hidesAll: Bool {
        !categories.isEmpty
            && categories.allSatisfy { display.hiddenCategories.contains($0.key) }
    }

    private func row(_ category: Category) -> some View {
        let hidden = display.hiddenCategories.contains(category.key)
        return HStack(spacing: Theme.Spacing.md) {
            VStack(alignment: .leading, spacing: 4) {
                Text(category.title)
                    .font(.system(size: 28, weight: .medium))
                Text(RomanianCount.phrase(category.stationCount, one: "post", many: "posturi"))
                    .font(.system(size: 20))
                    .foregroundStyle(.secondary)
            }
            .opacity(hidden ? 0.55 : 1)
            Spacer(minLength: Theme.Spacing.md)
            Image(systemName: "eye.slash")
                .font(.system(size: 28, weight: .semibold))
                .opacity(hidden ? 1 : 0)
                .accessibilityHidden(true)
        }
        .padding(.vertical, 4)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityValue(hidden ? "Ascunsă" : "Afișată")
    }
}
