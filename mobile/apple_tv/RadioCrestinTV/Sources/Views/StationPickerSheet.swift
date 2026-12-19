import SwiftUI

/// Settings' list of every station, to pick the ones "Ascunde unele" hides
/// or the only ones "Doar unele" shows (`StationFilter`): a row per
/// station with its logo, a press marks or unmarks it. On the left, what
/// the marks do and "Arată toate", which clears them. A long list, so no
/// "Gata": Back closes it, as Apple TV's own lists.
struct StationPickerSheet: View {
    @Binding var filter: StationFilter
    /// Every station of the catalog, hidden ones too, by name.
    let stations: [Station]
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
        // Opens on the list, at the first station.
        .defaultFocus($focused, stations.first?.slug)
    }

    private var side: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            Text(title)
                .font(.system(size: 48, weight: .heavy))
            Text(explanation)
                .font(.system(size: 26))
                .foregroundStyle(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
                // tvOS centres a wrapped line inside a button.
                .multilineTextAlignment(.leading)
            Text(status)
                .font(.system(size: 24, weight: .semibold))
                .foregroundStyle(showsAll ? Theme.recommended : Theme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)
                // tvOS centres a wrapped line inside a button.
                .multilineTextAlignment(.leading)
                .animation(.easeInOut(duration: 0.2), value: status)
            Button {
                filter.clearPicked()
            } label: {
                Label("Arată toate", systemImage: "arrow.counterclockwise")
                    .font(.system(size: 26, weight: .semibold))
            }
            .buttonStyle(.bordered)
            .buttonBorderShape(.capsule)
            .disabled(filter.picked.isEmpty)
            Text("Apasă Înapoi ca să închizi.")
                .font(.system(size: 20))
                .foregroundStyle(Theme.textTertiary)
        }
        .frame(width: 560, alignment: .leading)
    }

    private var list: some View {
        ScrollView {
            LazyVStack(spacing: 10) {
                ForEach(stations) { station in
                    Button {
                        filter.togglePicked(station.slug)
                    } label: {
                        StationPickerRow(
                            station: station,
                            mode: filter.mode,
                            isPicked: filter.picked.contains(station.slug)
                        )
                    }
                    .buttonStyle(.bordered)
                    .buttonBorderShape(.roundedRectangle(radius: 16))
                    .focused($focused, equals: station.slug)
                }
            }
            .padding(.vertical, 24)
            .padding(.horizontal, Theme.Spacing.md)
        }
        .scrollClipDisabled()
        .frame(width: 1000)
    }

    private var title: String {
        filter.mode == .hideSome ? "Posturi ascunse" : "Posturi afișate"
    }

    private var explanation: String {
        filter.mode == .hideSome
            ? "Apasă pe un post ca să-l ascunzi din toate listele. Postul care cântă acum nu se oprește."
            : "Apasă pe posturile pe care vrei să le vezi; celelalte dispar din toate listele."
    }

    /// Whether the marks leave nothing to show, so every station shows.
    private var showsAll: Bool {
        filter.showsAllForLackOfChoice(among: stations)
    }

    private var status: String {
        if showsAll {
            return "Niciun post ales, așa că se văd toate."
        }
        let shown = filter.apply(stations).count
        return "Se văd \(RomanianCount.phrase(shown, one: "post", many: "posturi")) din \(stations.count)."
    }
}

/// One station of the picker: its logo and name, and on the right what
/// the mark means: an eye crossed out for a hidden one, a check for one
/// of the only ones shown.
private struct StationPickerRow: View {
    let station: Station
    let mode: StationFilter.Mode
    let isPicked: Bool

    var body: some View {
        HStack(spacing: Theme.Spacing.md) {
            StationArtwork(
                station: station,
                cornerRadius: 10,
                targetSize: CGSize(width: 64, height: 64)
            )
            .opacity(isHidden ? 0.4 : 1)
            Text(station.title)
                .font(.system(size: 28, weight: .medium))
                .lineLimit(1)
                .opacity(isHidden ? 0.55 : 1)
            Spacer(minLength: Theme.Spacing.md)
            Image(systemName: mark)
                .font(.system(size: 28, weight: .semibold))
                .opacity(isPicked ? 1 : 0)
                .accessibilityHidden(true)
        }
        .padding(.vertical, 4)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityValue(isHidden ? "Ascuns" : "Afișat")
        .accessibilityAddTraits(isPicked ? .isSelected : [])
    }

    private var isHidden: Bool { mode == .hideSome && isPicked }

    private var mark: String {
        mode == .hideSome ? "eye.slash" : "checkmark"
    }
}
