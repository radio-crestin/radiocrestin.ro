import SwiftUI

extension EnvironmentValues {
    /// The API's maintenance notice while there is one
    /// (`AppState.maintenance`), set once at the root: the screens show it
    /// and leave out what needs the API.
    @Entry var maintenanceNotice: MaintenanceNotice?
}

/// The maintenance notice, on the brand's line after it: calm, the
/// stations still play. Never focusable, so the focus moves as it always
/// does; up to two lines, standing around the middle of the brand's line,
/// so nothing under it moves.
struct MaintenanceBanner: View {
    let notice: MaintenanceNotice

    /// Clear of the buttons in the top right corner on every screen that
    /// shows the brand (the station page has three).
    static let maxWidth: CGFloat = 900

    var body: some View {
        HStack(spacing: Theme.Spacing.md) {
            Image(systemName: "wrench.and.screwdriver.fill")
                .font(.system(size: 24, weight: .semibold))
                .foregroundStyle(Theme.primaryBright)
                .accessibilityHidden(true)
            Text(notice.text)
                .font(.system(size: 22, weight: .medium))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(2)
                .minimumScaleFactor(0.85)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 22)
        .padding(.vertical, 10)
        .background {
            RoundedRectangle(cornerRadius: 18, style: .continuous)
                .fill(Color.black.opacity(0.5))
                .overlay {
                    RoundedRectangle(cornerRadius: 18, style: .continuous)
                        .strokeBorder(Color.white.opacity(0.14), lineWidth: 1)
                }
        }
        .frame(maxWidth: Self.maxWidth, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}
