# macOS packaging

Builds [capri](../ui/README.md) and packages the `.app` into a DMG and a PKG for Apple silicon Macs.

```sh
cd build
uv run package                              # build, then write dist/*.dmg and dist/*.pkg
uv run package --formats pkg                # only the installer
uv run package --skip-build                 # package the last .app without rebuilding
uv run package --sign-identity "Developer ID Application: ... (TEAMID)"
uv run package --installer-identity "Developer ID Installer: ... (TEAMID)"
```

Output goes to `build/dist`. Requires Node.js, [pnpm](https://pnpm.io/installation), Go, Rust, uv (which runs this tool), and Xcode command line tools (`hdiutil`, `pkgbuild`, `productbuild`). Missing npm dependencies are installed with `pnpm install --frozen-lockfile`; pass `--no-install` to fail instead.

`--skip-build` reuses `ui/src-tauri/target/release/bundle/macos/<product>.app`; `--app` accepts a different bundle. Installers are named after the architecture of the app's executable (`arm64`, `x64` or `universal`), so `--app` can package an Intel app built on Apple silicon with `pnpm tauri build --target x86_64-apple-darwin`, which puts it under `target/x86_64-apple-darwin/release/bundle/macos`. Version and product name come from [package.json](../ui/package.json) and [tauri.conf.json](../ui/src-tauri/tauri.conf.json).

## Signing

`--sign-identity` signs the app and DMG with a Developer ID Application certificate, and `--installer-identity` signs the PKG with a Developer ID Installer certificate (default: `--sign-identity`). Without an identity the app is signed ad hoc, so the bundle verifies locally but still needs a Developer ID for distribution.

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

Tag a commit on main that CI ran on, such as main's latest. The release waits for that CI run, downloads the Apple Silicon and Intel `.app`s it built, then signs and packages each with `package --skip-build` on a macOS runner, so it ships what CI tested. It attaches both DMGs and `SHA256SUMS.txt`; the PKG is left out for now. A tag with a hyphen, such as `v0.1.0-beta.1`, makes a prerelease. To sign and notarize, add the repository secrets listed at the top of the workflow; without them, the app is signed ad hoc.
