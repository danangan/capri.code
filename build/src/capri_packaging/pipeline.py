"""Builds the Tauri app and packages it into macOS installers."""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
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
            path / "backend-go/go.mod"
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
    for tool in ("pnpm", "go", "cargo"):
        if shutil.which(tool) is None:
            raise BuildError(f"{tool} is required but not on PATH")

    ui = app_repo / "ui"

    if install and not (ui / "node_modules/.bin/tauri").exists():
        run(["pnpm", "install", "--frozen-lockfile"], cwd=ui)

    # Tauri's beforeBuildCommand builds the frontend and the Go backend sidecar.
    # Only the .app is bundled here; this project creates the installers.
    env = os.environ.copy()
    if signing_identity:
        env["APPLE_SIGNING_IDENTITY"] = signing_identity
    run(["pnpm", "tauri", "build", "--bundles", "app"], cwd=ui, env=env)


def sign_app(app: App, identity: str) -> None:
    base = ["codesign", "--force"]
    if identity != "-":
        base += ["--options", "runtime", "--timestamp"]
    run([*base, "--sign", identity, "--deep", str(app.path)])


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
    cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None
) -> None:
    print("+", " ".join(cmd), flush=True)
    try:
        subprocess.run(cmd, cwd=cwd, env=env, check=True)
    except subprocess.CalledProcessError as exc:
        raise BuildError(
            f"command failed with exit code {exc.returncode}: {cmd[0]}"
        ) from exc
    except FileNotFoundError as exc:
        raise BuildError(f"{cmd[0]} is required but not on PATH") from exc
