# Changelog

Generated on every merge to main from the commit messages: one file per version in `changelog/` (table below), and
the same notes on the GitHub release. Never edit these files by hand.

Every commit subject follows Conventional Commits, `type(scope)!: summary`, so it lands in the right section:

| Type | Section | | Type | Section |
|---|---|---|---|---|
| `feat` | Added | | `deprecate` | Deprecated |
| `fix` | Fixed | | `remove` | Removed |
| `perf`, `refactor`, `deps` | Changed | | `docs` | Documentation |
| `security` | Security | | `chore`, `ci`, `test`, `style`, `build` | left out |

Add a trailer line `Upgrade-note: <what a project must do by hand after updating>` for every manual step, and
`BREAKING CHANGE: <what breaks>` (or `!` after the type) when it breaks something. Versions: breaking → major (minor
while 0.x), `feat` → minor, anything else → patch; the pull request labels `release:minor` / `release:major` override.
Example:

    feat(admin): secret fields render masked

    Upgrade-note: list credential fields in secret_fields on each admin

After updating, read every version newer than the one you had and do each step under Upgrade notes. For a long
explanation that doesn't fit a commit, a pull request may also add `changelog/unreleased/<short-name>.md`.

| Version | Date | Pull request |
|---|---|---|
| [v0.4.0](changelog/v0.4.0.md) | 2026-12-10 | #8 |
| [v0.3.0](changelog/v0.3.0.md) | 2026-12-09 | #7 |
| [v0.2.0](changelog/v0.2.0.md) | 2026-12-09 | #6 |
| [v0.1.1](changelog/v0.1.1.md) | 2026-12-07 | #5 |
| [v0.1.0](changelog/v0.1.0.md) | 2026-12-02 | #4 |
| [v0.0.10](changelog/v0.0.10.md) | 2026-12-02 | #3 |
| [v0.0.9](changelog/v0.0.9.md) | 2026-12-02 |  |
| [v0.0.8](changelog/v0.0.8.md) | 2025-08-13 |  |
| [v0.0.7](changelog/v0.0.7.md) | 2025-08-12 |  |
| [v0.0.6](changelog/v0.0.6.md) | 2025-08-12 |  |
| [v0.0.5](changelog/v0.0.5.md) | 2025-04-11 |  |
| [v0.0.4](changelog/v0.0.4.md) | 2024-07-15 |  |
| [v0.0.3](changelog/v0.0.3.md) | 2024-07-15 |  |
| [v0.0.2](changelog/v0.0.2.md) | 2024-07-15 |  |
| [v0.0.1](changelog/v0.0.1.md) | 2024-07-15 |  |
