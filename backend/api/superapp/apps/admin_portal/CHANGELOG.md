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
| [v0.21.0](changelog/v0.21.0.md) | 2026-12-12 | #27 |
| [v0.20.0](changelog/v0.20.0.md) | 2026-12-12 | #26 |
| [v0.19.0](changelog/v0.19.0.md) | 2026-12-12 | #25 |
| [v0.18.0](changelog/v0.18.0.md) | 2026-12-12 | #24 |
| [v0.17.0](changelog/v0.17.0.md) | 2026-12-12 | #23 |
| [v0.16.0](changelog/v0.16.0.md) | 2026-12-12 | #22 |
| [v0.15.0](changelog/v0.15.0.md) | 2026-12-12 | #21 |
| [v0.14.0](changelog/v0.14.0.md) | 2026-12-11 | #20 |
| [v0.13.2](changelog/v0.13.2.md) | 2026-12-11 | #19 |
| [v0.13.1](changelog/v0.13.1.md) | 2026-12-11 | #18 |
| [v0.13.0](changelog/v0.13.0.md) | 2026-12-11 | #17 |
| [v0.12.2](changelog/v0.12.2.md) | 2026-12-10 | #27 |
| [v0.12.1](changelog/v0.12.1.md) | 2026-12-10 | #26 |
| [v0.12.0](changelog/v0.12.0.md) | 2026-12-10 | #25 |
| [v0.11.0](changelog/v0.11.0.md) | 2026-12-10 | #24 |
| [v0.10.1](changelog/v0.10.1.md) | 2026-12-10 | #23 |
| [v0.10.0](changelog/v0.10.0.md) | 2026-12-09 | #22 |
| [v0.9.0](changelog/v0.9.0.md) | 2026-12-09 | #20 |
| [v0.8.0](changelog/v0.8.0.md) | 2026-12-09 | #19 |
| [v0.7.0](changelog/v0.7.0.md) | 2026-12-09 | #18 |
| [v0.6.0](changelog/v0.6.0.md) | 2026-12-09 | #21 |
| [v0.5.0](changelog/v0.5.0.md) | 2026-12-09 | #15 |
| [v0.4.3](changelog/v0.4.3.md) | 2026-12-09 | #17 |
| [v0.4.2](changelog/v0.4.2.md) | 2026-12-09 | #16 |
| [v0.4.1](changelog/v0.4.1.md) | 2026-12-07 | #14 |
| [v0.4.0](changelog/v0.4.0.md) | 2026-12-02 | #10 |
| [v0.3.0](changelog/v0.3.0.md) | 2026-12-02 | #11 |
| [v0.2.0](changelog/v0.2.0.md) | 2026-12-02 | #12 |
| [v0.1.0](changelog/v0.1.0.md) | 2026-12-02 | #13 |
| [v0.0.33](changelog/v0.0.33.md) | 2026-12-02 | #9 |
| [v0.0.32](changelog/v0.0.32.md) | 2026-12-02 |  |
| [v0.0.31](changelog/v0.0.31.md) | 2026-12-02 |  |
| [v0.0.30](changelog/v0.0.30.md) | 2026-12-02 |  |
| [v0.0.29](changelog/v0.0.29.md) | 2026-05-17 |  |
| [v0.0.28](changelog/v0.0.28.md) | 2025-06-17 |  |
| [v0.0.27](changelog/v0.0.27.md) | 2025-04-15 |  |
| [v0.0.26](changelog/v0.0.26.md) | 2025-04-11 |  |
| [v0.0.25](changelog/v0.0.25.md) | 2025-02-25 |  |
| [v0.0.24](changelog/v0.0.24.md) | 2024-09-25 |  |
| [v0.0.23](changelog/v0.0.23.md) | 2024-09-25 |  |
| [v0.0.22](changelog/v0.0.22.md) | 2024-09-25 |  |
| [v0.0.21](changelog/v0.0.21.md) | 2024-09-25 |  |
| [v0.0.20](changelog/v0.0.20.md) | 2024-09-25 |  |
| [v0.0.19](changelog/v0.0.19.md) | 2024-09-25 |  |
| [v0.0.18](changelog/v0.0.18.md) | 2024-09-25 |  |
| [v0.0.17](changelog/v0.0.17.md) | 2024-09-25 |  |
| [v0.0.16](changelog/v0.0.16.md) | 2024-09-25 |  |
| [v0.0.15](changelog/v0.0.15.md) | 2024-09-25 |  |
| [v0.0.14](changelog/v0.0.14.md) | 2024-07-30 |  |
| [v0.0.13](changelog/v0.0.13.md) | 2024-07-30 |  |
| [v0.0.12](changelog/v0.0.12.md) | 2024-07-30 |  |
| [v0.0.11](changelog/v0.0.11.md) | 2024-07-30 |  |
| [v0.0.10](changelog/v0.0.10.md) | 2024-07-23 |  |
| [v0.0.9](changelog/v0.0.9.md) | 2024-07-22 |  |
| [v0.0.8](changelog/v0.0.8.md) | 2024-07-16 |  |
| [v0.0.7](changelog/v0.0.7.md) | 2024-07-16 |  |
| [v0.0.6](changelog/v0.0.6.md) | 2024-07-15 |  |
| [v0.0.5](changelog/v0.0.5.md) | 2024-07-15 |  |
| [v0.0.4](changelog/v0.0.4.md) | 2024-07-15 |  |
| [v0.0.3](changelog/v0.0.3.md) | 2024-07-15 |  |
| [v0.0.2](changelog/v0.0.2.md) | 2024-07-15 |  |
| [v0.0.1](changelog/v0.0.1.md) | 2024-07-15 |  |
