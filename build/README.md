# macOS packaging

Builds [Capri](../ui/README.md) and packages the `.app` into a DMG and a PKG for Apple silicon Macs.

```sh
cd build
uv run package                              # build, then write dist/*.dmg and dist/*.pkg
uv run package --formats pkg                # only the installer
uv run package --skip-build                 # package the last .app without rebuilding
uv run package --sign-identity "Developer ID Application: ... (TEAMID)"
uv run package --installer-identity "Developer ID Installer: ... (TEAMID)"
```

Output goes to `build/dist`. Requires Node.js, [pnpm](https://pnpm.io/installation), Rust, uv, and Xcode command line tools (`hdiutil`, `pkgbuild`, `productbuild`). Missing npm and Python dependencies are installed with `pnpm install --frozen-lockfile` and `uv sync --locked`; pass `--no-install` to fail instead. The app is built for this Mac's architecture, since PyInstaller can't cross-compile the backend.

`--skip-build` reuses `ui/src-tauri/target/release/bundle/macos/<product>.app`; `--app` accepts a different bundle. Installers are named after the architecture of the app's executable (`arm64`, `x64` or `universal`), so `--app` can package an Intel app built on Apple silicon with `pnpm tauri build --target x86_64-apple-darwin`, which puts it under `target/x86_64-apple-darwin/release/bundle/macos`. Version and product name come from [package.json](../ui/package.json) and [tauri.conf.json](../ui/src-tauri/tauri.conf.json).

## Signing

`--sign-identity` signs the app and DMG with a Developer ID Application certificate, and `--installer-identity` signs the PKG with a Developer ID Installer certificate (default: `--sign-identity`). Without an identity the app is signed ad hoc, so the bundle verifies locally but still needs a Developer ID for distribution. The backend sidecar is signed with [sidecar.entitlements](src/capri_packaging/sidecar.entitlements): it unpacks Python to a temp folder at launch, and the hardened runtime otherwise refuses to load that Python because another team signed it.

For distribution outside the App Store, notarize after signing:

```sh
xcrun notarytool submit dist/Capri-0.1.0-arm64.dmg --keychain-profile <profile> --wait
xcrun stapler staple dist/Capri-0.1.0-arm64.dmg
```

## Releases

[release.yml](../.github/workflows/release.yml) publishes a GitHub release when a `v*` tag is pushed. Set the version in [package.json](../ui/package.json) first, since the tag must match it:

```sh
git tag v0.1.0 && git push origin v0.1.0
```

Tag a commit on main that CI ran on, such as main's latest. The release waits for that CI run, downloads the Apple Silicon and Intel `.app`s it built, then signs and packages each with `package --skip-build` on a macOS runner, so it ships what CI tested. It attaches both DMGs, their updater archives and signatures, `latest.json`, and `SHA256SUMS.txt`; the PKG is left out for now. A tag with a hyphen, such as `v0.1.0-beta.1`, makes a prerelease. To sign and notarize the app, add the Apple repository secrets listed at the top of the workflow; without them, the app is signed ad hoc.

### Updater signing

The built app checks the latest release's `latest.json` at most once every 24 hours. It installs an update only after the user chooses **Update now**, then relaunches. The **Settings → General → Updates** checkbox is on by default; turning it off stops the checks. Development builds don't check.

The updater's signature key is separate from the Apple certificate. Set `TAURI_SIGNING_PRIVATE_KEY` (and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` if needed) in the repository's Actions secrets before tagging a release with updater support. Its public half is already in `ui/src-tauri/tauri.conf.json`. The release fails early if the private key is missing. Keep this private key across releases; changing it means installing a build with the new public key by hand before automatic updates can resume.

`package --skip-build --app /path/to/Capri.app --sign-updater` re-signs that app with `--sign-identity` (or ad hoc), archives the whole `.app`, and writes its version-bound updater signature. The release does this before packaging the DMG, so the updater gets the same signed app CI built. It maps `arm64` and `x64` to Tauri's `darwin-aarch64-app` and `darwin-x86_64-app` targets in `latest.json`.
