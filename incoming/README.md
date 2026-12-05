# Releases and the incoming folder

A TilePrint release has these files, all named with the version: `TilePrint-vX.Y.Z-windows-portable.zip` (and a smaller `.7z`),
`TilePrint-vX.Y.Z-macos.dmg`, `TilePrint-vX.Y.Z-linux-x86_64.AppImage`, `TilePrint-vX.Y.Z-android.apk`, `TilePrint-vX.Y.Z-source.zip`
and `SHA256SUMS.txt`. The release notes are the section of [`CHANGELOG.md`](../CHANGELOG.md) for the version.

## The version

The version lives in the [`VERSION`](../VERSION) file (for example `0.5.0`). `pyproject.toml` and `src/tileprint/__init__.py` must carry
the same number, and the Android app reads `VERSION` itself. For every new version:
1. change `VERSION` and the two files above;
2. add a section `## [X.Y.Z]` at the top of `CHANGELOG.md`. CI fails if the section or a matching number is missing.

## Three ways to publish

1. **Sync (normal way).** New project files reach `main` with a version that has no release yet, for example synced by GitHub Zip Sync.
   **Release on VERSION change** runs the tests, builds the Windows, macOS and Linux packages and the Android APK, and publishes the
   release `vX.Y.Z`. Nothing else to do. If the version already has a release, the run does nothing.
2. **By hand.** Open the *Actions* tab, choose **Release on VERSION change**, press *Run workflow*. It releases the version in `VERSION`.
   Tick *force* to rebuild and replace the files of a version that is already released.
3. **Zip drop.** Put a project `.zip` here and push to `main`. The **Incoming → Build → Release** workflow:
   1. takes the newest zip (by version order),
   2. replaces the whole project with its contents (this folder and `.github/workflows/` are kept),
   3. runs the tests and builds TilePrint for Windows, macOS and Linux,
   4. only if everything succeeded: commits the new project state and deletes the zip,
   5. publishes the release `vX.Y.Z`.

   The version is read from the `VERSION` file inside the zip (fallback: the number in the zip file name, for example `tileprint-0.2.0.zip`).
   If that tag already exists, the last number is bumped automatically (`0.1.9` becomes `0.1.10`), so every drop produces a new release.

If a build fails, **nothing is published**. In the sync case the repository keeps the new files: fix the problem and sync again with a
higher version, or run the workflow by hand. In the zip case nothing is committed and the zip stays here.

An Android problem never blocks the desktop release: the Android job may fail and the release still goes out without the APK.

Workflow files change only with a sync or a normal commit: a workflow run cannot change them. GitHub Zip Sync updates them if its token
has the *Workflows* permission.
