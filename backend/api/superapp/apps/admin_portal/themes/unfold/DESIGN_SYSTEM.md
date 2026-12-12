# Unfold theme: design system

The Unfold theme's look: django-unfold's own defaults drawn through the admin's components. Open it when you design
for a project on `SUPERAPP_THEME = "unfold"`; it lists only where it differs from the dashboard theme, whose
[DESIGN_SYSTEM.md](../dashboard/DESIGN_SYSTEM.md) covers everything else (structure, patterns, behaviour, copy).

## What changes

Only tokens ([tokens.css](tokens.css)): the same templates, components, patterns and copy rules apply.

| | Unfold | Dashboard |
|---|---|---|
| Neutrals | Tailwind gray (`--color-base-*`: unfold's oklch scale) | slate (light), zinc (dark) |
| Accent | purple `#9333EA` (`--color-primary-600`) | cobalt `#314EF4` |
| Font | Inter (unfold's static files; Regular and SemiBold preloaded) | the system font |
| Title | 24/32 semibold, −0.01em | 28/36 bold |
| Sidebar | 288 px, white with a right border, items 36 px, **active item on a gray pill** in accent text, group labels 600 | 240 px, a 1 px `--border` hairline on its right edge, 30 px items, active in accent text without a pill |
| Top bar | 64 px with a bottom border | 60 px, a hairline only when scrolled |
| Feedback colours | Tailwind green / red / amber / blue at 100 and 700 | Stripe's feedback scales |
| Shadows | Tailwind's (`shadow-sm` … `shadow-xl`) | Sail's |
| Backdrop | dark (gray-900 at 60 %) | light slate at 70 % (dark: near-black at 60 %) |
| Motion | Tailwind's ease (`0.4, 0, 0.2, 1`), 75-500 ms | Sail's, 80-400 ms |
| Table rows | 44 px (36 compact) | 40 px (32 compact) |

Dark mode is unfold's: gray-900 page, gray-800 panels and borders, purple-400 links.

## Custom colour

`SUPERAPP_THEME_ACCENT` works the same as in the dashboard theme ([themes/colors.py](../colors.py)) and also sets
unfold's `--color-primary-50` … `950`, so unfold's own pages follow it.
