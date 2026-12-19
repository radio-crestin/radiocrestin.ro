import SwiftUI

extension EnvironmentValues {
    /// The API's maintenance notice while there is one
    /// (`AppState.maintenance`), set once at the root: the screens show the
    /// app's maintenance notice (`MaintenanceBanner`) and leave out what
    /// needs the API.
    @Entry var maintenanceNotice: MaintenanceNotice?
}

/// The maintenance notice, on the brand's line after it, as a notification:
/// a title and a line under it. The app's own words, not the API's, which
/// say the stations will be back while they play on. Never focusable, so
/// the focus moves as it always does; it stands around the middle of the
/// brand's line, so nothing under it moves.
struct MaintenanceBanner: View {
    static let title = "Radio Creștin este în mentenanță"
    static let message = "De obicei, posturile se aud în continuare, dar unele "
        + "părți ale aplicației s-ar putea să nu funcționeze o vreme."

    /// Clear of the buttons in the top right corner on every screen that
    /// shows the brand (the station page has three).
    static let maxWidth: CGFloat = 900

    var body: some View {
        HStack(alignment: .top, spacing: Theme.Spacing.md) {
            Image(systemName: "wrench.and.screwdriver.fill")
                .font(.system(size: 22, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .frame(width: 44, height: 44)
                .background(Circle().fill(Theme.primary))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(Self.title)
                    .font(.system(size: 24, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                Text(Self.message)
                    .font(.system(size: 22))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .minimumScaleFactor(0.85)
        }
        .padding(.leading, 14)
        .padding(.trailing, 24)
        .padding(.vertical, 14)
        .background {
            RoundedRectangle(cornerRadius: 22, style: .continuous)
                .fill(Color.black.opacity(0.55))
                .overlay {
                    RoundedRectangle(cornerRadius: 22, style: .continuous)
                        .strokeBorder(Color.white.opacity(0.14), lineWidth: 1)
                }
        }
        .frame(maxWidth: Self.maxWidth, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}
