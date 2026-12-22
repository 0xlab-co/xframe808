"""Offline checks only. Never invoke codesign, the keychain, or Apple services."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import package_macos as mac


APP = "Developer ID Application: Example Co (ABCDEFGHIJ)"
INSTALLER = "Developer ID Installer: Example Co (ABCDEFGHIJ)"
ENV = dict(MAC_APP_IDENTITY=APP, MAC_INSTALLER_IDENTITY=INSTALLER, MAC_NOTARY_PROFILE="example")


class PackagingTests(unittest.TestCase):
    def test_local_is_default_even_if_release_variables_are_set(self):
        settings = mac.settings([], ENV)
        self.assertIsNone(settings.app_identity)
        self.assertIsNone(settings.installer_identity)
        self.assertIsNone(settings.profile)
        self.assertEqual(settings.output, Path("local/xFRAME808-3.6.0-arm64-local.dmg"))

    def test_release_modes_require_explicit_consistent_credentials(self):
        for mode in ("release-dmg", "release-pkg"):
            for name, value in (("MAC_APP_IDENTITY", ""), ("MAC_APP_IDENTITY", INSTALLER),
                                ("MAC_NOTARY_PROFILE", " "), ("MAC_NOTARY_PROFILE", "--help")):
                with self.subTest(mode=mode, name=name, value=value), self.assertRaises(ValueError):
                    mac.settings([mode], {**ENV, name: value})
        for installer in ("", APP, INSTALLER.replace("ABCDEFGHIJ", "0123456789")):
            with self.subTest(installer=installer), self.assertRaises(ValueError):
                mac.settings(["release-pkg"], {**ENV, "MAC_INSTALLER_IDENTITY": installer})

    def test_dmg_does_not_need_an_installer_certificate(self):
        dmg = mac.settings(["release-dmg"], {**ENV, "MAC_INSTALLER_IDENTITY": ""})
        self.assertEqual(dmg.output, Path("release/xFRAME808-3.6.0-arm64.dmg"))
        self.assertIsNone(dmg.installer_identity)
        pkg = mac.settings(["release-pkg"], ENV)
        self.assertEqual(pkg.output, Path("release/xFRAME808-3.6.0-arm64.pkg"))
        self.assertEqual(pkg.installer_identity, INSTALLER)

    def test_only_an_accepted_apple_response_passes(self):
        for status in ("Invalid", "Rejected", "In Progress", "accepted", None):
            with self.subTest(status=status), self.assertRaises(ValueError):
                mac.check_notary_response(json.dumps({"status": status, "id": "example"}))
        for malformed in ("", "[]", "{}", "Accepted", '{"message":"Accepted"}'):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                mac.check_notary_response(malformed)
        mac.check_notary_response('{"status":"Accepted","id":"example"}')

    def test_missing_or_stale_assets_cannot_be_distributed(self):
        with TemporaryDirectory() as tmp:
            originals = Path(tmp) / "source"
            bundled = Path(tmp) / "app/Contents/Resources/assets"
            originals.mkdir()
            bundled.mkdir(parents=True)
            for name in ("fonts/NotoSansTC-Variable.ttf", "fonts/OFL.txt", "Rubik-Latin.ttf", "Rubik-OFL.txt", "xframe.icns", "xframe.png", "xframe.svg", "xframe.ico"):
                (originals / name).parent.mkdir(exist_ok=True)
                (bundled / name).parent.mkdir(exist_ok=True)
                (originals / name).write_bytes(b"current")
                (bundled / name).write_bytes(b"current")
            mac.check_assets(originals, bundled)
            for name in ("fonts/NotoSansTC-Variable.ttf", "fonts/OFL.txt", "xframe.ico", "xframe.svg"):
                (originals / name).unlink()
                (bundled / name).unlink()
                with self.assertRaises(ValueError):
                    mac.check_assets(originals, bundled)
                (originals / name).write_bytes(b"current")
                (bundled / name).write_bytes(b"current")
            (bundled / "xframe.svg").write_bytes(b"old")
            with self.assertRaises(ValueError):
                mac.check_assets(originals, bundled)
            (bundled / "xframe.svg").write_bytes(b"current")
            (bundled / "Rubik-OFL.txt").unlink()
            (originals / "Rubik-OFL.txt").unlink()
            with self.assertRaises(ValueError):
                mac.check_assets(originals, bundled)

    def test_release_binary_cannot_be_ad_hoc_untimestamped_or_unhardened(self):
        signature = (f"Authority={APP}\nTeamIdentifier=ABCDEFGHIJ\n"
                     "CodeDirectory v=20500 size=123 flags=0x10000(runtime) hashes=1\n"
                     "Timestamp=Jan 1, 2026 at 2:03:04 PM\n")
        mac.check_signature(signature, APP)
        mac.check_signature("Signature=adhoc\n", None)
        for wrong in ("Signature=adhoc\n", signature.replace(APP, INSTALLER),
                      signature.replace("Timestamp=", "Signed Time="),
                      signature.replace("(runtime)", "(none)")):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                mac.check_signature(wrong, APP)

    @unittest.skipIf(os.name == "nt", "Requires POSIX executable modes")
    def test_require_one_bundled_executable_ffmpeg_and_reject_external_link(self):
        with TemporaryDirectory() as tmp:
            app = Path(tmp) / "example.app"
            folder = app / "Contents/Frameworks/imageio_ffmpeg/binaries"
            folder.mkdir(parents=True)
            with self.assertRaises(ValueError):
                mac.bundled_ffmpeg(app)
            helper = folder / "ffmpeg-macos-aarch64-v9"
            helper.touch(mode=0o755)
            self.assertEqual(mac.bundled_ffmpeg(app), helper.resolve())
            helper.unlink()
            external = Path(tmp) / "external"
            external.touch(mode=0o755)
            try:
                helper.symlink_to(external)
            except OSError as exc:
                self.skipTest(f"Cannot create symlinks on this host: {exc}")
            with self.assertRaises(ValueError):
                mac.bundled_ffmpeg(app)

    def test_failed_validation_cannot_publish_or_overwrite_a_release(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "release/example.dmg"
            with self.assertRaisesRegex(ValueError, "Invalid"):
                with mac.staged_package(root, target) as staged:
                    staged.write_bytes(b"unverified")
                    mac.check_notary_response('{"status":"Invalid"}')
            self.assertFalse(target.exists())
            self.assertFalse(list(root.rglob("*.dmg")))
            with mac.staged_package(root, target) as staged:
                staged.write_bytes(b"ready")
            self.assertEqual(target.read_bytes(), b"ready")
            with self.assertRaises(FileExistsError):
                with mac.staged_package(root, target) as staged:
                    staged.write_bytes(b"overwritten")
            self.assertEqual(target.read_bytes(), b"ready")

    def test_signed_internal_build_does_not_notarize_or_produce_an_unsigned_fallback(self):
        with self.assertRaisesRegex(ValueError, "MAC_APP_IDENTITY"):
            mac.settings(["signed-dmg"], {})
        with self.assertRaisesRegex(ValueError, "MAC_APP_IDENTITY"):
            mac.settings(["signed-dmg"], {"MAC_APP_IDENTITY": INSTALLER})
        for env in (ENV, {"MAC_APP_IDENTITY": APP}):
            result = mac.settings(["signed-dmg"], env)
            self.assertEqual(result.app_identity, APP)
            self.assertIsNone(result.installer_identity)
            self.assertIsNone(result.profile)
            self.assertEqual(result.output, Path("internal/xFRAME808-3.6.0-macOS-arm64-signed.dmg"))
