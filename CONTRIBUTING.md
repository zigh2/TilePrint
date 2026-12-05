# Contributing to TilePrint

Thanks for helping. Bug reports, small fixes and ideas are all welcome.

## Getting started
1. Fork the repository and create a branch.
2. Desktop app: `python -m venv .venv`, activate it, then `pip install -r requirements-dev.txt`.
3. Run the tests: `python -m pytest -q`.
4. Android app (optional): the Kotlin engine must match the desktop one. From `android/` run `gradle :core:test` (Gradle 8.10.2, JDK 17).
   `android/gen_parity.py` regenerates the shared test data when the layout rules change.

## Pull requests
- Keep a change focused and add or update a test when behaviour changes.
- A new version needs three things: change `VERSION`, make `pyproject.toml` and `src/tileprint/__init__.py` say the same, and add a
  `## [X.Y.Z]` section to `CHANGELOG.md`. The changelog section becomes the release notes.
- Do not commit signing keys, keystores or `local.properties`.

## What CI checks
Every push to `main` and every pull request runs:
- the Python tests, and a PyInstaller build of the app on Windows, macOS and Linux with a self-test of each built app;
- a repository hygiene check: required files exist, the version is the same in `VERSION`, `pyproject.toml` and the package and has a
  changelog section, no keystore or `local.properties` is tracked, no placeholder owner is left in the docs, and relative links in
  Markdown files point to existing files;
- for changes under `android/`: the engine tests and a release build of the APK.

## Releases
See [incoming/README.md](incoming/README.md): a release starts by itself when a new `VERSION` reaches `main`.
