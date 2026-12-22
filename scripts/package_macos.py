"""Build local, Developer ID signed internal, or explicitly notarized macOS packages."""

import argparse
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
NAME = "xFRAME808"
IDENTIFIER = "com.0xlab.xframe808"
VERSION = "3.6.0"


@dataclass(frozen=True)
class Settings:
    output: Path
    app_identity: str | None = None
    installer_identity: str | None = None
    profile: str | None = None


def settings(args: list[str], env: Mapping[str, str]) -> Settings:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="local",
                        choices=("local", "signed-dmg", "release-dmg", "release-pkg"))
    mode = parser.parse_args(args).mode
    stem = f"{NAME}-{VERSION}-arm64"
    if mode == "local":
        return Settings(Path("local") / f"{stem}-local.dmg")
    extension = mode.split("-")[1]
    app = env.get("MAC_APP_IDENTITY", "").strip()
    installer = env.get("MAC_INSTALLER_IDENTITY", "").strip() if extension == "pkg" else None
    profile = env.get("MAC_NOTARY_PROFILE", "").strip()
    if not re.fullmatch(r"Developer ID Application: .+ \([A-Z0-9]{10}\)", app):
        raise ValueError("Set MAC_APP_IDENTITY to the full Developer ID Application name.")
    if mode == "signed-dmg":
        return Settings(Path("internal") / f"{NAME}-{VERSION}-macOS-arm64-signed.dmg", app)
    if installer is not None and not (
        re.fullmatch(r"Developer ID Installer: .+ \([A-Z0-9]{10}\)", installer)
        and installer.endswith(app[-12:])
    ):
        raise ValueError("Set MAC_INSTALLER_IDENTITY to a Developer ID Installer for the same team.")
    if not profile or profile.startswith("-"):
        raise ValueError("Set MAC_NOTARY_PROFILE to an existing notarytool profile name.")
    return Settings(Path("release") / f"{stem}.{extension}", app, installer, profile)


def check_notary_response(response: str) -> None:
    info = json.loads(response)
    if not isinstance(info, dict) or info.get("status") != "Accepted":
        raise ValueError(f"Apple did not accept this package: {info}")


def check_assets(source: Path, bundled: Path) -> None:
    for name in ("Rubik-Latin.ttf", "Rubik-OFL.txt", "xframe.icns", "xframe.png",
                 "xframe.svg", "xframe.ico",
                 "fonts/NotoSansTC-Variable.ttf", "fonts/OFL.txt"):
        if not (source / name).is_file():
            raise ValueError(f"Required asset missing: {name}")
    for path in source.rglob("*"):
        if path.is_file() and path.name != ".DS_Store":
            copy = bundled / path.relative_to(source)
            if not copy.is_file() or copy.read_bytes() != path.read_bytes():
                raise ValueError(f"Missing or damaged asset: {copy}")


def check_signature(details: str, identity: str | None, *, runtime: bool = True) -> None:
    lines = details.splitlines()
    if not identity:
        if "Signature=adhoc" not in lines:
            raise ValueError("Expected an ad-hoc signature for the local build.")
        return
    if f"Authority={identity}" not in lines or not re.search(r"(?m)^Timestamp=.+", details):
        raise ValueError(f"Missing expected signing authority or secure timestamp: {identity}")
    if runtime and not re.search(r"flags=0x[0-9a-f]+\([^)]*\bruntime\b", details):
        raise ValueError("Hardened Runtime is required.")


def bundled_ffmpeg(app: Path) -> Path:
    folder = app / "Contents/Frameworks/imageio_ffmpeg/binaries"
    binaries = list(folder.glob("ffmpeg-*"))
    if len(binaries) != 1:
        raise ValueError(f"Expected one bundled ffmpeg in {folder}.")
    binary = binaries[0].resolve()
    if not (binary.is_relative_to(app.resolve()) and binary.is_file() and os.access(binary, os.X_OK)):
        raise ValueError(f"Invalid bundled ffmpeg: {binary}")
    return binary


@contextmanager
def staged_package(dist: Path, target: Path, *, local: bool = False) -> Iterator[Path]:
    # Do not expose partially signed or rejected files under the delivery path.
    dist.mkdir(parents=True, exist_ok=True)
    if not local and (target.exists() or target.is_symlink()):
        raise FileExistsError(f"Release already exists: {target}. Move it before rebuilding.")
    with TemporaryDirectory(prefix=".build-", dir=dist) as temp:
        staged = Path(temp) / target.name
        yield staged
        target.parent.mkdir(parents=True, exist_ok=True)
        if local:
            staged.replace(target)
        else:
            os.link(staged, target)  # Same filesystem, atomically refuse to overwrite.


def capture(*args: str | Path) -> str:
    result = subprocess.run(args, check=False, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stdout}{result.stderr}")
    return result.stdout


def run(*args: str | Path) -> None:
    subprocess.run(args, check=True)


def verify_signature(path: Path, identity: str | None, *, runtime: bool = True) -> None:
    run("codesign", "--verify", "--strict", "--deep", "--all-architectures", path)
    # codesign -d writes the signature metadata to stderr.
    details = subprocess.run(["codesign", "-d", "--verbose=4", path], check=True,
                             stderr=subprocess.PIPE, text=True).stderr
    check_signature(details, identity, runtime=runtime)


def freeze(work: Path, identity: str | None) -> Path:
    import imageio_ffmpeg

    assets = ROOT / "assets"
    icon = assets / "xframe.icns"
    ffmpeg_dir = Path(imageio_ffmpeg.__file__).parent / "binaries"
    helpers = list(ffmpeg_dir.glob("ffmpeg-*"))
    if len(helpers) != 1 or not icon.is_file():
        raise ValueError("Expected one imageio-ffmpeg binary and assets/xframe.icns.")
    run("lipo", "-verify_arch", "arm64", helpers[0])
    os.environ["PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR"] = "1"
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(work / "pyinstaller-cache")
    run(sys.executable, "-m", "PyInstaller", "--onedir", "--windowed",
        "--distpath", work / "dist", "--workpath", work / "build", "--specpath", work,
        "--name", NAME, "--target-arch", "arm64", "--osx-bundle-identifier", IDENTIFIER,
        "--icon", icon, "--add-data", f"{assets}:assets", "--collect-all", "imageio_ffmpeg",
        "--add-binary", f"{helpers[0]}:imageio_ffmpeg/binaries",
        *(["--codesign-identity", identity] if identity else []), ROOT / "main.py")

    app = work / "dist" / f"{NAME}.app"
    contents = app / "Contents"
    check_assets(assets, contents / "Resources/assets")
    # The generic PyInstaller CLI produces CFBundleShortVersionString = 0.0.0.
    # Update it before the final outer signature. Nested code was signed by PyInstaller.
    plist = contents / "Info.plist"
    metadata = plistlib.loads(plist.read_bytes())
    metadata.update(CFBundleVersion=VERSION, CFBundleShortVersionString=VERSION, LSMinimumSystemVersion="13.0")
    plist.write_bytes(plistlib.dumps(metadata))
    flags = ["--options", "runtime", "--timestamp"] if identity else []
    run("codesign", "--force", "--sign", identity or "-", *flags, app)
    helper = bundled_ffmpeg(app)
    run("lipo", "-verify_arch", "arm64", contents / "MacOS" / NAME)
    run("lipo", "-verify_arch", "arm64", helper)
    verify_signature(helper, identity)
    verify_signature(app, identity)
    run(helper, "-hide_banner", "-version")
    return app


def make_container(app: Path, package: Path, config: Settings) -> None:
    if config.installer_identity:
        run("productbuild", "--component", app, "/Applications",
            "--sign", config.installer_identity, "--timestamp", package)
    else:
        folder = package.parent / "volume"
        folder.mkdir()
        (folder / "Applications").symlink_to("/Applications")
        run("ditto", app, folder / app.name)
        run("hdiutil", "create", "-volname", NAME, "-srcfolder", folder,
            "-fs", "HFS+", "-format", "UDZO", package)
        if config.app_identity:
            run("codesign", "--sign", config.app_identity, "--timestamp",
                "--identifier", IDENTIFIER + ".dmg", package)


def verify_container(package: Path, config: Settings) -> None:
    if config.installer_identity:
        details = capture("pkgutil", "--check-signature", package)
        if config.installer_identity not in details:
            raise ValueError("Unexpected installer signing authority.")
    else:
        run("hdiutil", "verify", package)
        if config.app_identity:
            verify_signature(package, config.app_identity, runtime=False)


def notarize(app: Path, package: Path, config: Settings) -> None:
    # Apple recommends submitting and stapling only the outermost container.
    response = capture("xcrun", "notarytool", "submit", package, "--keychain-profile",
                       config.profile, "--wait", "--output-format", "json")
    print(response)
    check_notary_response(response)
    run("xcrun", "stapler", "staple", package)
    run("xcrun", "stapler", "validate", package)
    verify_container(package, config)
    run("spctl", "--assess", "--verbose=4", "--type", "execute", app)
    kind = ["install"] if config.installer_identity else ["open", "--context", "context:primary-signature"]
    run("spctl", "--assess", "--verbose=4", "--type", *kind, package)


def main() -> None:
    config = settings(sys.argv[1:], os.environ)
    if sys.platform != "darwin" or platform.machine() != "arm64" or sys.version_info[:2] != (3, 12):
        raise ValueError("Use native Apple Silicon macOS with Python 3.12.")
    dist = ROOT / "dist"
    target = dist / config.output
    local = config.app_identity is None
    destination = target.parent / f"{NAME}.app"
    if local and (destination.exists() or destination.is_symlink()):
        raise FileExistsError(f"Move the existing local test app before rebuilding: {destination}")
    with staged_package(dist, target, local=local) as package:
        app = freeze(package.parent, config.app_identity)
        make_container(app, package, config)
        verify_container(package, config)
        if local:
            destination.parent.mkdir(parents=True, exist_ok=True)
            app.rename(destination)
            print(f"Local test only (ad-hoc, not notarized): {destination}")
        elif config.profile is not None:
            notarize(app, package, config)
        else:
            print("Developer ID signed for internal use only. Not submitted for notarization.")
    print(f"Package: {target}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Build stopped: {exc}")
