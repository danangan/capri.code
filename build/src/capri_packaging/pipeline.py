"""Builds the Tauri app and packages it into macOS installers."""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

BUNDLE_DIR = Path("ui/src-tauri/target/release/bundle/macos")


class BuildError(RuntimeError):
    pass


@dataclass(frozen=True)
class App:
    path: Path
    product: str
    version: str
    identifier: str
    arch: str

    @property
    def stem(self) -> str:
        return f"{self.product.replace(' ', '-')}-{self.version}-{self.arch}"


def find_repo(start: Path) -> Path:
    for path in (start, *start.parents):
        if (path / "ui/src-tauri/tauri.conf.json").is_file() and (
            path / "backend/pyproject.toml"
        ).is_file():
            return path
    raise BuildError(f"{start} is not inside the capri repository")


def load_app(repo: Path, app_path: Path | None = None) -> App:
    conf = json.loads((repo / "ui/src-tauri/tauri.conf.json").read_text())
    version = json.loads((repo / "ui/package.json").read_text())["version"]
    product = conf["productName"]

    if app_path is None:
        app_path = locate_app(repo, product)
    if not app_path.is_dir():
        raise BuildError(f"no app bundle at {app_path}")

    return App(
        path=app_path,
        product=product,
        version=version,
        identifier=conf["identifier"],
        arch=app_arch(app_path),
    )


# lipo's names -> the installer's
ARCH_NAMES = {"arm64": "arm64", "x86_64": "x64"}


def app_arch(app_path: Path) -> str:
    """The architecture the app's executable is built for, which can differ from this
    machine's when it was cross-compiled."""
    info = plistlib.loads((app_path / "Contents/Info.plist").read_bytes())
    executable = app_path / "Contents/MacOS" / info["CFBundleExecutable"]
    result = subprocess.run(
        ["lipo", "-archs", str(executable)], check=False, capture_output=True, text=True
    )
    if result.returncode != 0:
        raise BuildError(
            f"can't read the architecture of {executable}: {result.stderr.strip()}"
        )
    archs = result.stdout.split()
    if len(archs) > 1:
        return "universal"
    if archs[0] not in ARCH_NAMES:
        raise BuildError(
            f"{executable} is for {archs[0]}, which isn't a Mac architecture"
        )
    return ARCH_NAMES[archs[0]]


def locate_app(repo: Path, product: str) -> Path:
    bundle = repo / BUNDLE_DIR
    expected = bundle / f"{product}.app"
    if expected.is_dir():
        return expected

    found = sorted(bundle.glob("*.app"))
    if len(found) == 1:
        return found[0]
    if not found:
        raise BuildError(f"no .app in {bundle}; run without --skip-build first")
    raise BuildError(
        f"several .app bundles in {bundle}; choose one with --app: "
        + ", ".join(p.name for p in found)
    )


def build(app_repo: Path, *, install: bool, signing_identity: str | None) -> None:
    for tool in ("pnpm", "uv", "cargo"):
        if shutil.which(tool) is None:
            raise BuildError(f"{tool} is required but not on PATH")

    ui = app_repo / "ui"

    if install and not (ui / "node_modules/.bin/tauri").exists():
        run(["pnpm", "install", "--frozen-lockfile"], cwd=ui)

    backend = app_repo / "backend"
    if install and not (backend / ".venv/bin/pyinstaller").exists():
        run(["uv", "sync", "--locked"], cwd=backend)

    # Tauri's beforeBuildCommand builds the frontend and the PyInstaller sidecar.
    # Only the .app is bundled here; this project creates the installers.
    env = os.environ.copy()
    if signing_identity:
        env["APPLE_SIGNING_IDENTITY"] = signing_identity
    run(["pnpm", "tauri", "build", "--bundles", "app"], cwd=ui, env=env)


def write_updater_manifest(
    directory: Path, *, repository: str, tag: str, version: str
) -> Path:
    """Write the static Tauri manifest for the signed macOS updater assets."""
    platforms = {}
    for archive in directory.glob("*.tar.gz"):
        arch = archive.name.removesuffix(".tar.gz").rsplit("-", 1)[-1]
        target = {
            "arm64": "darwin-aarch64-app",
            "x64": "darwin-x86_64-app",
        }.get(arch)
        if target is None:
            raise BuildError(f"unknown updater architecture: {archive}")
        # tauri signer writes a base64 signature file; latest.json expects that string.
        signature = archive.with_suffix(archive.suffix + ".sig").read_text().strip()
        platforms[target] = {
            "signature": signature,
            "url": f"https://github.com/{repository}/releases/download/{tag}/{archive.name}",
        }
    if set(platforms) != {"darwin-aarch64-app", "darwin-x86_64-app"}:
        raise BuildError("both macOS updater archives and signatures are required")
    manifest = {
        "version": version,
        "notes": f"See the Capri {version} release notes on GitHub.",
        "pub_date": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "platforms": platforms,
    }
    path = directory / "latest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    return path


def updater_asset_name(app: App) -> str:
    return f"{app.stem}.tar.gz"


def sign_updater_archive(app: App, output: Path, *, repo: Path) -> Path:
    """Archive and sign the exact app after its Apple signature is final."""
    output.parent.mkdir(parents=True, exist_ok=True)
    run(["tar", "-czf", str(output), "-C", str(app.path.parent), app.path.name])
    run(
        [
            "pnpm",
            "tauri",
            "signer",
            "sign",
            "--app-version",
            app.version,
            str(output),
        ],
        cwd=repo / "ui",
        quiet=True,
    )
    return output


SIDECAR_ENTITLEMENTS = Path(__file__).with_name("sidecar.entitlements")


def sign_app(app: App, identity: str) -> None:
    """Signs everything, then the sidecars again with their entitlements, then the
    bundle again without --deep, which would drop those entitlements."""
    base = ["codesign", "--force"]
    if identity != "-":
        base += ["--options", "runtime", "--timestamp"]
    base += ["--sign", identity]
    run([*base, "--deep", str(app.path)])
    main = plistlib.loads((app.path / "Contents/Info.plist").read_bytes())[
        "CFBundleExecutable"
    ]
    for sidecar in sorted((app.path / "Contents/MacOS").iterdir()):
        if sidecar.name != main:
            run([*base, "--entitlements", str(SIDECAR_ENTITLEMENTS), str(sidecar)])
    run([*base, str(app.path)])


def make_dmg(app: App, output: Path, *, signing_identity: str | None) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "stage"
        stage.mkdir()
        shutil.copytree(app.path, stage / app.path.name, symlinks=True)
        (stage / "Applications").symlink_to("/Applications")

        run(
            [
                "hdiutil",
                "create",
                "-volname",
                app.product,
                "-srcfolder",
                str(stage),
                "-fs",
                "HFS+",
                "-format",
                "UDZO",
                "-ov",
                str(output),
            ]
        )

    if signing_identity:
        run(
            [
                "codesign",
                "--force",
                "--timestamp",
                "--sign",
                signing_identity,
                str(output),
            ]
        )
    return output


def make_pkg(app: App, output: Path, *, signing_identity: str | None) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        component = Path(tmp) / "component.pkg"
        run(
            [
                "pkgbuild",
                "--component",
                str(app.path),
                "--install-location",
                "/Applications",
                "--identifier",
                app.identifier,
                "--version",
                app.version,
                str(component),
            ]
        )
        run(
            [
                "productbuild",
                "--package",
                str(component),
                "--identifier",
                f"{app.identifier}.installer",
                "--version",
                app.version,
                str(output),
            ]
        )

    if signing_identity:
        signed = output.with_suffix(".signed.pkg")
        signed.unlink(missing_ok=True)
        run(
            [
                "productsign",
                "--sign",
                signing_identity,
                str(output),
                str(signed),
            ]
        )
        signed.replace(output)
    return output


def run(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    quiet: bool = False,
) -> None:
    print("+", " ".join(cmd), flush=True)
    try:
        subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            check=True,
            stdout=subprocess.DEVNULL if quiet else None,
        )
    except subprocess.CalledProcessError as exc:
        raise BuildError(
            f"command failed with exit code {exc.returncode}: {cmd[0]}"
        ) from exc
    except FileNotFoundError as exc:
        raise BuildError(f"{cmd[0]} is required but not on PATH") from exc
