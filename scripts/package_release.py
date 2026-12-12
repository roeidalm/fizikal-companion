#!/usr/bin/env python3
"""Package tracked integration code and deployment instructions for a release."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, default=ROOT / ".local/release")
    args = parser.parse_args()
    version = args.version.removeprefix("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        parser.error("A stable semantic version is required")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    component = json.loads((ROOT / "custom_components/fizikal_companion/manifest.json").read_text())
    if project["version"] != version or component["version"] != version:
        parser.error("Project and integration versions must match the release tag")
    notes = ROOT / "releases" / f"v{version}.md"
    if not notes.is_file():
        parser.error("Reviewed release notes are required")
    args.output.mkdir(parents=True, exist_ok=True)
    names = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z",
                                     "custom_components/fizikal_companion"]).decode().split("\0")
    package = args.output / "fizikal_companion.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in sorted(filter(None, names)):
            source = ROOT / name
            if source.is_symlink() or not source.is_file():
                raise ValueError("Only reviewed regular integration files may be released")
            bundle.write(source, Path(name).relative_to("custom_components").as_posix())
    compose = args.output / "docker-compose.yml"
    compose.write_bytes((ROOT / "deploy/docker-compose.release.yml").read_bytes())
    (args.output / "release-notes.md").write_bytes(notes.read_bytes())
    checksums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in [package, compose]]
    (args.output / "SHA256SUMS").write_text("".join(checksums))
    print(json.dumps({"version": version, "artifacts": [package.name, compose.name, "SHA256SUMS"]}))


if __name__ == "__main__":
    main()
