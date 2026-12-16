"""Command line entry point: package [options]."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .pipeline import (
    BuildError,
    build,
    find_repo,
    load_app,
    make_dmg,
    make_pkg,
    sign_app,
    sign_updater_archive,
    updater_asset_name,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="package",
        description="Build capri and package it as macOS installers.",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path.cwd(),
        help="repository root (default: current directory)",
    )
    parser.add_argument(
        "--app",
        type=Path,
        help="use an existing .app instead of looking in the Tauri bundle directory",
    )
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="package the existing .app without running pnpm/Tauri",
    )
    parser.add_argument(
        "--formats",
        default="dmg,pkg",
        help="comma-separated installers to create: dmg, pkg (default: dmg,pkg)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="output directory (default: build/dist in the repository)",
    )
    parser.add_argument(
        "--sign-identity",
        help="Developer ID Application identity; signs the app and DMG",
    )
    parser.add_argument(
        "--installer-identity",
        help="Developer ID Installer identity; signs the PKG (defaults to --sign-identity)",
    )
    parser.add_argument(
        "--sign-updater",
        action="store_true",
        help="only sign the app, then create and sign its updater archive (requires the updater key)",
    )
    parser.add_argument(
        "--no-install",
        action="store_true",
        help="do not install pnpm or uv dependencies when they are missing",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    formats = {part.strip().lower() for part in args.formats.split(",") if part.strip()}
    if args.sign_updater and not args.skip_build:
        sys.exit("error: --sign-updater needs --skip-build, so it archives the finished app")
    if not formats:
        sys.exit("error: --formats needs at least one of: dmg, pkg")
    unknown = formats - {"dmg", "pkg"}
    if unknown:
        sys.exit(f"unknown format(s): {', '.join(sorted(unknown))}")

    try:
        repo = find_repo(args.repo.resolve())
        app_path = args.app.resolve() if args.app else None
        if not args.skip_build:
            # The freshly built app is picked up from the bundle directory below.
            build(
                repo, install=not args.no_install, signing_identity=args.sign_identity
            )

        app = load_app(repo, app_path)
        # Even after Tauri signed it during the build, since Tauri doesn't give the
        # sidecar its entitlements. Ad hoc without an identity, so the bundle verifies.
        sign_app(app, args.sign_identity or "-")
        out = args.out.resolve() if args.out else repo / "build/dist"
        if args.sign_updater:
            artifacts = [
                sign_updater_archive(app, out / updater_asset_name(app), repo=repo)
            ]
            for artifact in artifacts:
                print(artifact)
            return
        installer_identity = args.installer_identity or args.sign_identity
        artifacts = []
        if "dmg" in formats:
            artifacts.append(
                make_dmg(
                    app, out / f"{app.stem}.dmg", signing_identity=args.sign_identity
                )
            )
        if "pkg" in formats:
            artifacts.append(
                make_pkg(
                    app, out / f"{app.stem}.pkg", signing_identity=installer_identity
                )
            )
    except BuildError as exc:
        sys.exit(f"error: {exc}")

    for artifact in artifacts:
        print(artifact)
