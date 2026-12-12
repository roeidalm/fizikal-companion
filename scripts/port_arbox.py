#!/usr/bin/env python3
"""Reproduce the application port from the pinned, local source archive.

The provider transport is deliberately excluded. Subsequent Fizikal changes
are maintained in the port itself; this script refuses to overwrite it.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
REVISION = "cdde74e5c6c9867f750c995a72935e0341fe2c12"


def transform(text: str) -> str:
    for old, new in [
        ("arbox-server", "fizikal-server"),
        ("arbox-companion", "fizikal-companion"),
        ("arbox_client", "provider_client"),
        ("ArboxAuthError", "ProviderAuthError"),
        ("ArboxError", "ProviderError"),
        ("ArboxClient", "FizikalProvider"),
        ("Arbox", "Fizikal"),
        ("ARBOX", "FIZIKAL_COMPANION"),
        ("arbox", "fizikal_companion"),
        ("ארבוקס", "פיזיקל"),
    ]:
        text = text.replace(old, new)
    return text


def main() -> None:
    source = ROOT / ".local/arbox-source-cdde74e"
    destination = ROOT / "fizikal-server"
    if destination.exists():
        raise SystemExit("Port exists; refusing to overwrite maintained changes")
    previous = ROOT / "custom_components/fizikal_companion"
    if previous.exists():
        shutil.move(previous, ROOT / ".local/prototype-ha")
    records = []
    groups = [("arbox-server", "fizikal-server"),
              ("custom_components/arbox", "custom_components/fizikal_companion"),
              ("tests/ha", "tests/ha")]
    for origin, target in groups:
        for path in sorted((source / origin).rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            relative = path.relative_to(source / origin)
            if str(relative) == "app/arbox_client.py":
                continue
            content = path.read_bytes()
            output = ROOT / target / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            try:
                content.decode("utf-8")
                result = transform(content.decode("utf-8")).encode("utf-8")
            except UnicodeDecodeError:
                result = content
            output.write_bytes(result)
            records.append({"source": str(path.relative_to(source)),
                            "target": str(output.relative_to(ROOT)),
                            "source_sha256": hashlib.sha256(content).hexdigest(),
                            "ported_sha256": hashlib.sha256(result).hexdigest()})
    manifest = {"source_repository": "https://github.com/roeidalm/arbox-companion",
                "source_revision": REVISION, "transforms": "scripts/port_arbox.py:transform",
                "excluded": ["arbox-server/app/arbox_client.py"], "files": records}
    (ROOT / "research/port-manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(f"Ported {len(records)} reviewed source paths; upstream transport excluded")


if __name__ == "__main__":
    main()
