import SwiftUI

/// Brand palette for Apple TV. Mirrors `lib/tv/tv_theme.dart` so the iPhone,
/// Android TV, and Apple TV apps feel like the same product.
enum Theme {
    // Brand
    static let primary = Color(red: 0.91, green: 0.12, blue: 0.39)        // #E91E63
    static let primaryLight = Color(red: 0.97, green: 0.73, blue: 0.82)   // #F8BBD0
    static let primaryDark = Color(red: 0.56, green: 0.0, blue: 0.20)     // #8F0133
    /// The "Pentru tine" row's sparkles, as on the phone and Android TV.
    static let recommended = Color(red: 0.96, green: 0.62, blue: 0.04)    // #F59E0B

    // Surfaces
    static let background = Color(red: 0.04, green: 0.04, blue: 0.04)     // #0A0A0A
    static let surface = Color(red: 0.10, green: 0.10, blue: 0.10)        // #1A1A1A
    static let surfaceVariant = Color(red: 0.15, green: 0.15, blue: 0.15) // #252525

    // Text
    static let textPrimary = Color.white
    static let textSecondary = Color.white.opacity(0.70)
    static let textTertiary = Color.white.opacity(0.50)

    /// Small accent text on a dark picture (the home hero's status line):
    /// #FF5C93. The brand pink itself is too dark for it there, 3.2:1 on
    /// the #383838 a white logo's backdrop comes to; this one keeps 4.0:1
    /// (computed), over WCAG AA's 3:1 for bold text of its size.
    static let primaryBright = Color(red: 1.0, green: 0.36, blue: 0.58)

    // Second lines: a station's song under its name, a Settings row's
    // subtitle. White-alpha text takes its contrast from what is behind
    // it, and a Settings row's `.card` platter lightens on focus, so each
    // state has its own colour. Ratios against WCAG AA's 4.5:1 for normal
    // text; the platter ones were measured on the tvOS 27 simulator (dark
    // scheme), the page ones computed.

    /// On the #232323 unfocused platter: renders #919191, 4.99:1. On the
    /// page (#0A0A0A), under a station without focus: #858585, 5.3:1.
    static let cardSubtitle = textTertiary
    /// On the #484848 focused platter: renders #C8C8C8, 5.47:1. The
    /// unfocused colour there renders #A2A2A2, only 3.58:1. On the page,
    /// under the focused station: #B5B5B5, 9.6:1.
    static let cardSubtitleFocused = textSecondary

    /// A station's name while its card is without focus: dimmer than the
    /// focused one's white, so the focused station stands out by its
    /// caption too. On the page: renders #C2C2C2, 11:1.
    static let cardTitle = Color.white.opacity(0.75)

    // Spacing
    enum Spacing {
        static let xs: CGFloat = 4
        static let sm: CGFloat = 8
        static let md: CGFloat = 16
        static let lg: CGFloat = 24
        static let xl: CGFloat = 32
        static let xxl: CGFloat = 48
    }

    enum Radius {
        static let sm: CGFloat = 6
        static let md: CGFloat = 12
        static let lg: CGFloat = 16
    }
}
