"""Make a per-user Windows installer from an existing x64 xFRAME808 folder.

Requires Python 3.12 with Pillow and an NSIS 3 Unicode compiler with MUI2.
Run from any folder. Both --stage and --output are relative to the caller.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image

HERE = Path(__file__).resolve().parent
VERSION = "3.5.1"
MAIN = "xFRAME808.exe"
UNINSTALL = "Uninstall-xFRAME808.exe"


def check_program(program: Path) -> None:
    """Fail before publishing a package with a missing or wrong-platform launcher."""
    with program.open("rb") as source:
        header = source.read(64)
        if len(header) == 64 and header[:2] == b"MZ":
            source.seek(int.from_bytes(header[60:64], "little"))
            pe = source.read(26)
            if pe[:6] == b"PE\0\0\x64\x86" and pe[24:26] == b"\x0b\x02":
                return
    raise ValueError(f"Expected a Windows x64 launcher at {program}")


def payload(stage: Path) -> list[Path]:
    files = []
    # NSIS embeds these paths in quoted commands. Reject ambiguous names before
    # compilation rather than risk extracting or deleting a different file.
    seen = {UNINSTALL.casefold()}
    for item in sorted(stage.rglob("*")):
        rel = item.relative_to(stage)
        if item.is_symlink() or item.is_junction():
            raise ValueError(f"Cannot package a symbolic link or junction: {rel}")
        if item.name in {".DS_Store", "Thumbs.db"} or item.name.startswith("._"):
            continue
        if re.search(r'[\x00-\x1f<>:"/\\|?*$]', item.name) or item.name.endswith((" ", ".")):
            raise ValueError(f"Invalid filename for the Windows package: {rel}")
        normalized = str(rel).casefold()
        if normalized in seen:
            raise ValueError(f"Conflicting destination path: {rel}")
        seen.add(normalized)
        if item.is_file():
            files.append(rel)
    if Path(MAIN) not in files:
        raise ValueError(f"Select the folder containing {MAIN}.")
    check_program(stage / MAIN)
    return files


def write_manifest(stage: Path, files: list[Path], scratch: Path) -> None:
    """Enumerate installed files. Never recursively delete an installation folder."""
    install, remove = [], []
    dirs = set()
    current = None
    for path in files:
        if current != path.parent:
            current = path.parent
            sub = "" if current == Path(".") else "\\" + str(current).replace("/", "\\")
            install.append(f'SetOutPath "$INSTDIR{sub}"')
        install.append(f'File "${{PAYLOAD}}/{path.as_posix()}"')
        winpath = str(path).replace("/", "\\")
        remove.append(f'Delete "$INSTDIR\\{winpath}"')
        dirs.update(path.parents)
    dirs.discard(Path("."))
    for folder in sorted(dirs, key=lambda p: (-len(p.parts), str(p))):
        winpath = str(folder).replace("/", "\\")
        remove.append(f'RMDir "$INSTDIR\\{winpath}"')
    kib = sum(((stage / p).stat().st_size + 1023) // 1024 for p in files)
    install.append(f'!define PAYLOAD_KIB {kib}')
    for filename, lines in (("install.nsh", install), ("remove.nsh", remove)):
        (scratch / filename).write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def build(stage: Path, output: Path, makensis: str, replace: bool) -> None:
    stage = stage.resolve(strict=True)
    output = output.absolute()
    if not stage.is_dir() or output.suffix.lower() != ".exe":
        raise ValueError("Specify an input directory and an output .exe.")
    if output.resolve().is_relative_to(stage) or output.is_symlink():
        raise ValueError("The output must be a separate .exe outside the payload.")
    if output.exists() and not replace:
        raise FileExistsError("The installer already exists. Pass --replace to rebuild it.")
    if "$" in str(stage) or '"' in str(stage):
        raise ValueError("Choose a staging folder without dollar signs or quotes.")
    files = payload(stage)
    compiler = shutil.which(makensis)
    if not compiler:
        raise FileNotFoundError("NSIS 3 is required. Provide --makensis or add it to PATH.")
    compiler = Path(compiler).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="nsis-", dir=output.parent) as tmp:
        scratch = Path(tmp)
        write_manifest(stage, files, scratch)
        shutil.copyfile(HERE / "windows_internal.nsi", scratch / "windows_internal.nsi")
        with Image.open(HERE.parent / "assets" / "xframe.png") as icon:
            icon.save(scratch / "xframe.ico", format="ICO")
        opt = "/" if sys.platform == "win32" else "-"
        args = ["INPUTCHARSET", "UTF8", "V3", "WX", f"DVERSION={VERSION}", f"DPAYLOAD={stage}"]
        command = [str(compiler), *[opt + arg if arg != "UTF8" else arg for arg in args],
                   "windows_internal.nsi"]
        environment = os.environ.copy()
        # A locally extracted Homebrew bottle needs its own embedded include path.
        shared = compiler.parent.parent / "share" / "nsis"
        if (shared / "Include" / "MUI2.nsh").is_file():
            environment["NSISDIR"] = str(shared)
        subprocess.run(command, cwd=scratch, env=environment, check=True)
        result = scratch / "xFRAME808-Windows.exe"
        if replace:
            result.replace(output)
        else:
            os.link(result, output)
    print(f"Packaged {len(files)} files in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True, help="Directory with xFRAME808.exe")
    parser.add_argument("--output", type=Path, required=True, help="Destination Setup.exe")
    parser.add_argument("--makensis", default="makensis", help="NSIS 3 compiler path")
    parser.add_argument("--replace", action="store_true", help="Replace a previous installer on success")
    options = parser.parse_args()
    try:
        build(options.stage, options.output, options.makensis, options.replace)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Windows installer build stopped: {error}")
