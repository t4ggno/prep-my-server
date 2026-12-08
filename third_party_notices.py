from __future__ import annotations

import ast
from importlib import metadata
import platform
import subprocess
import sysconfig
import sys
from pathlib import Path

NOTICES_FILE = "THIRD_PARTY_NOTICES.md"
BINARY_TYPECODES = {"BINARY", "EXTENSION"}


def bundled_binaries(analysis_toc: Path) -> list[Path]:
    sources: set[Path] = set()
    pending = [ast.literal_eval(analysis_toc.read_text(encoding="utf-8"))]
    while pending:
        node = pending.pop()
        if isinstance(node, (list, tuple)):
            if len(node) == 3 and node[2] in BINARY_TYPECODES and isinstance(node[1], str):
                sources.add(Path(node[1]))
            else:
                pending.extend(node)
        elif isinstance(node, dict):
            pending.extend(node.values())
    return sorted(sources)


def debian_package(path: Path) -> str | None:
    resolved = path.resolve()
    candidates = {path, resolved}
    if resolved.parts[1:2] == ("usr",):
        candidates.add(Path("/", *resolved.parts[2:]))
    for candidate in sorted(candidates):
        completed = subprocess.run(
            ["dpkg-query", "--search", str(candidate)],
            text=True,
            capture_output=True,
            check=False,
        )
        if completed.returncode == 0:
            return completed.stdout.split(":", 1)[0].strip()
    return None


def python_license() -> str:
    license_path = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    if not license_path.is_file():
        raise RuntimeError(f"The Python licence is missing at {license_path}.")
    return license_path.read_text(encoding="utf-8").strip()


def pyinstaller_license() -> tuple[str, str]:
    distribution = metadata.distribution("pyinstaller")
    license_files = [
        file for file in distribution.files or () if file.name.upper().startswith("COPYING")
    ]
    if not license_files:
        raise RuntimeError("The PyInstaller licence file is missing from its installation.")
    text = Path(distribution.locate_file(license_files[0])).read_text(encoding="utf-8")
    return distribution.version, text.strip()


def debian_copyright(package: str) -> str:
    copyright_path = Path("/usr/share/doc") / package.split(":", 1)[0] / "copyright"
    if not copyright_path.is_file():
        raise RuntimeError(f"The copyright file of {package} is missing at {copyright_path}.")
    return copyright_path.read_text(encoding="utf-8", errors="replace").strip()


def write_notices(*, analysis_toc: Path, output_path: Path) -> Path:
    python_prefix = Path(sys.base_prefix).resolve()
    packages: dict[str, list[str]] = {}
    for binary in bundled_binaries(analysis_toc):
        package = debian_package(binary)
        if package:
            packages.setdefault(package, []).append(binary.name)
        elif not binary.resolve().is_relative_to(python_prefix):
            raise RuntimeError(f"Cannot determine the licence of bundled library {binary}.")

    pyinstaller_version, pyinstaller_text = pyinstaller_license()
    sections = [
        "# Third-party notices",
        f"## Python {platform.python_version()}",
        f"```text\n{python_license()}\n```",
        f"## PyInstaller {pyinstaller_version} bootloader",
        f"```text\n{pyinstaller_text}\n```",
    ]
    for package, files in sorted(packages.items()):
        sections.append(f"## {package} ({', '.join(sorted(files))})")
        sections.append(f"```text\n{debian_copyright(package)}\n```")

    output_path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    return output_path
