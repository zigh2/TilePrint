# Changelog

## [0.5.0]

### Added
- **Info edges**: choose which of the four sheet edges (top, right, bottom, left) may carry information. An edge that is not selected keeps no margin, so more of the poster fits on each sheet. The arrow band (neighbour arrows + page number) sits on the first selected edge (top, then bottom, left, right) and is rotated on the sides. Desktop and Android.
- **Margin size** presets: None, Narrow (4 mm), Standard (10 mm), Wide (20 mm), plus the exact value. Zero margins are allowed.
- A live "printable area" readout, and a note when an edge reaches the paper edge (most printers cannot print within 3–5 mm of it) or when no edge is selected.
- Frame sides that lie on the paper edge are no longer drawn (nothing to cut there).

### Changed
- Crop marks, overlap ticks and the footer only appear where their edge has room; the footer and the scale ruler need the bottom edge and a margin of at least 5 mm.
- Text next to an edge without margin stays at least 6 mm inside the paper.
- Defaults are unchanged: all four edges, 10 mm margin, 9 mm arrow band give pixel-identical sheets to 0.4.0.

### Repository
- Workflows: job time limits, least-privilege `permissions`, and a cancel-in-progress `concurrency` group for the Android check.
- Dependabot: monthly grouped updates for GitHub Actions, pip and Gradle.
- **A release now starts on its own when new project files reach `main` with a new `VERSION`** (synced with GitHub Zip Sync, a normal commit
  or a web upload). The new *Release on VERSION change* workflow tests, builds the desktop packages and the Android APK and publishes the
  release, with every file named with the version. Before, only a zip dropped into `incoming/` produced a release with the Android APK.
  It can also be run by hand from the Actions tab.
- Repository hygiene check in `build.yml`: required files, one version in `VERSION`, `pyproject.toml` and the package, a changelog section for it,
  no tracked keystore, no placeholder owner and working relative links in the Markdown files.
- Community files for the public repository: CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, issue forms and a pull request template.
- Dependabot no longer proposes Compose BOM, Android Gradle plugin and Kotlin jumps, which need a planned toolchain upgrade (a newer BOM already
  needs AGP 9.1 and compileSdk 37).
- `README.md` and `incoming/README.md` describe the three ways to release.
