import base64
import json
import os
import subprocess
import plistlib
import tarfile
import unittest
import unittest.mock
from pathlib import Path
from tempfile import TemporaryDirectory

from capri_packaging.pipeline import (
    App,
    sign_updater_archive,
    updater_asset_name,
    write_updater_manifest,
)


class UpdaterArchiveTest(unittest.TestCase):
    def test_signs_the_finished_app_and_uses_its_release_architecture(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "Capri.app" / "Contents"
            bundle.mkdir(parents=True)
            (bundle / "Info.plist").write_bytes(
                plistlib.dumps({"CFBundleExecutable": "Capri"})
            )
            executable = bundle / "MacOS"
            executable.mkdir()
            (executable / "Capri").write_text("finished app")
            (executable / "Capri").chmod(0o755)
            app = App(
                path=root / "Capri.app",
                product="Capri",
                version="1.2.3",
                identifier="com.capri.desktop",
                arch="arm64",
            )
            archive = root / "dist" / updater_asset_name(app)
            (root / "ui").mkdir()
            private_key = root / "test-updater.key"
            subprocess.run(
                [
                    "pnpm",
                    "--dir",
                    "ui",
                    "tauri",
                    "signer",
                    "generate",
                    "--ci",
                    "-w",
                    str(private_key),
                ],
                cwd=Path(__file__).parents[2],
                check=True,
                capture_output=True,
            )
            env = os.environ.copy()
            env["TAURI_SIGNING_PRIVATE_KEY_PATH"] = str(private_key)
            with unittest.mock.patch.dict(os.environ, env, clear=True):
                result = sign_updater_archive(
                    app, archive, repo=Path(__file__).parents[2]
                )

            self.assertEqual(result, archive)
            self.assertEqual(archive.name, "Capri-1.2.3-arm64.tar.gz")
            with tarfile.open(archive) as contents:
                self.assertIn("Capri.app/Contents/MacOS/Capri", contents.getnames())
                self.assertTrue(
                    contents.getmember("Capri.app/Contents/MacOS/Capri").mode & 0o100
                )
            signature = archive.with_suffix(archive.suffix + ".sig")
            self.assertTrue(signature.is_file())
            # A signature is not the archive: its trusted comment binds it to this version.
            text = base64.b64decode(signature.read_bytes()).decode()
            self.assertIn("1.2.3", text)

    def test_manifest_selects_both_tauri_macos_targets(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for arch in ("arm64", "x64"):
                archive = directory / f"Capri-1.2.3-{arch}.tar.gz"
                archive.write_bytes(b"archive")
                archive.with_suffix(".gz.sig").write_bytes(b"signature")
            path = write_updater_manifest(
                directory,
                repository="owner/repository",
                tag="v1.2.3",
                version="1.2.3",
            )
            manifest = json.loads(path.read_text())
            self.assertEqual(manifest["version"], "1.2.3")
            self.assertEqual(
                set(manifest["platforms"]),
                {"darwin-aarch64-app", "darwin-x86_64-app"},
            )
            platform = manifest["platforms"]["darwin-aarch64-app"]
            self.assertEqual(platform["signature"], base64.b64encode(b"signature").decode())
            self.assertEqual(
                platform["url"],
                "https://github.com/owner/repository/releases/download/v1.2.3/Capri-1.2.3-arm64.tar.gz",
            )


if __name__ == "__main__":
    unittest.main()
