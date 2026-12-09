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

Output goes to `build/dist`. Requires Node.js, [pnpm](https://pnpm.io/installation), Rust, uv, and Xcode command line tools (`hdiutil`, `pkgbuild`, `productbuild`). Missing npm and Python dependencies are installed with `pnpm install --frozen-lockfile` and `uv sync --locked`; pass `--no-install` to fail instead.

`--skip-build` reuses `ui/src-tauri/target/release/bundle/macos/<product>.app`; `--app` accepts a different bundle. Version and product name come from [package.json](../ui/package.json) and [tauri.conf.json](../ui/src-tauri/tauri.conf.json).

## Signing

`--sign-identity` signs the app and DMG with a Developer ID Application certificate, and `--installer-identity` signs the PKG with a Developer ID Installer certificate (default: `--sign-identity`). Without an identity the app is signed ad hoc, so the bundle verifies locally but still needs a Developer ID for distribution. The backend sidecar is signed with [sidecar.entitlements](src/capri_packaging/sidecar.entitlements): it unpacks Python to a temp folder at launch, and the hardened runtime otherwise refuses to load that Python because another team signed it.

For distribution outside the App Store, notarize after signing:

```sh
xcrun notarytool submit dist/capri-0.1.0-arm64.dmg --keychain-profile <profile> --wait
xcrun stapler staple dist/capri-0.1.0-arm64.dmg
```

## Releases

[release.yml](../.github/workflows/release.yml) publishes a GitHub release when a `v*` tag is pushed. Set the version in [package.json](../ui/package.json) first, since the tag must match it:

```sh
git tag v0.1.0 && git push origin v0.1.0
```

Tag a commit on main that CI ran on, such as main's latest. The release waits for that CI run, downloads the `.app` it built, then signs and packages it with `package --skip-build` on a macOS runner, so it ships what CI tested. It attaches the DMG and `SHA256SUMS.txt`; the PKG is left out for now. A tag with a hyphen, such as `v0.1.0-beta.1`, makes a prerelease. To sign and notarize, add the repository secrets listed at the top of the workflow; without them, the app is signed ad hoc.
