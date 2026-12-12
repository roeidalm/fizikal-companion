"""Encrypted offline migration of our server's state, never native-app secrets.

Only this application's known state files are accepted. Provider credential
files must use the current synthetic demo format. Device identity, attestation
material and native app storage are not inputs to this tool.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
from urllib.parse import quote

from .runtime_lock import LOCK_NAME, exclusive_state

ROOT_FILES = {"settings.json", "connections.json", "demo-state.json", "credentials.json",
              "google-calendar.json", "fizikal_companion.db", "discord-delivery.db"}
MAX_FILES = 1024
MAX_BYTES = 1024 * 1024 * 1024
FORMAT = "fizikal-companion-state-v1"


class TransferError(ValueError):
    pass


def allowed(name: str) -> bool:
    if name in ROOT_FILES:
        return True
    parts = PurePosixPath(name).parts
    return bool(len(parts) == 3 and parts[0] == "connections"
                and re.fullmatch(r"brand-[a-f0-9]{16}", parts[1])
                and parts[2] in {"credentials.json", "demo-state.json"})


def validate_file(name: str, path: Path) -> None:
    if not allowed(name) or path.is_symlink() or not path.is_file():
        raise TransferError("Unknown, linked or unsupported state file; review it separately")
    if name.endswith(".json"):
        value = json.loads(path.read_text())
        if not isinstance(value, dict):
            raise TransferError("Invalid Companion JSON state")
        if PurePosixPath(name).name == "credentials.json":
            if (value.get("mode") != "demo" or set(value) - {"mode", "configured", "whitelabel", "user_id"}):
                raise TransferError("Provider authentication cannot be transferred by this tool; supported reauthorization is required")


def age_command(arguments: list[str], *, source, output) -> None:
    executable = shutil.which("age")
    if not executable:
        raise TransferError("Install the age encryption CLI on the transfer host")
    try:
        result = subprocess.run([executable, *arguments], stdin=source, stdout=output,
                                stderr=subprocess.PIPE, timeout=300)
    except subprocess.TimeoutExpired:
        raise TransferError("Encryption or decryption timed out") from None
    if result.returncode:
        # Subprocess errors can contain paths or credential material. Keep them private.
        raise TransferError("Encryption or decryption failed; no destination state was activated")


def copy_database(source: Path, destination: Path) -> None:
    uri = "file:" + quote(str(source), safe="/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as original, sqlite3.connect(destination) as snapshot:
        original.backup(snapshot)
    destination.chmod(0o600)


def export_state(data_dir: Path, output: Path, recipients_file: Path) -> dict:
    data_dir = data_dir.resolve()
    output = output.absolute()
    if output.resolve().is_relative_to(data_dir):
        raise TransferError("Store the encrypted backup outside the running data directory")
    if output.suffix != ".age":
        raise TransferError("Use an .age extension for encrypted state backups")
    if not recipients_file.is_file() or recipients_file.resolve().is_relative_to(data_dir):
        raise TransferError("Keep the backup recipients file outside server state")
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with exclusive_state(data_dir, create=False), tempfile.TemporaryDirectory(prefix="fizikal-export-") as tmp:
        staging = Path(tmp)
        files = []
        for source in sorted(data_dir.rglob("*")):
            relative = source.relative_to(data_dir).as_posix()
            if source.is_symlink():
                raise TransferError("Linked state files cannot be exported")
            if source.is_dir():
                if relative != "connections" and not re.fullmatch(r"connections/brand-[a-f0-9]{16}", relative):
                    raise TransferError("Unknown state directory; review it separately")
                continue
            if relative in {LOCK_NAME, ".DS_Store"}:
                continue
            if any(relative == database + suffix for database in ROOT_FILES if database.endswith(".db")
                   for suffix in ("-wal", "-shm", "-journal")):
                continue  # SQLite backup includes committed WAL data consistently.
            validate_file(relative, source)
            files.append((relative, source))
        if not files or len(files) > MAX_FILES:
            raise TransferError("Empty or oversized state inventory")
        manifest = {"format": FORMAT, "authentication": "synthetic_demo_only", "files": {}}
        total = 0
        with tempfile.TemporaryFile() as archive:
            with tarfile.open(fileobj=archive, mode="w") as bundle:
                for name, original in files:
                    snapshot = staging / name
                    snapshot.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    if name.endswith(".db"):
                        copy_database(original, snapshot)
                    else:
                        snapshot.write_bytes(original.read_bytes())
                        snapshot.chmod(0o600)
                    content = snapshot.read_bytes()
                    total += len(content)
                    if total > MAX_BYTES:
                        raise TransferError("State exceeds the backup size limit")
                    manifest["files"][name] = {"size": len(content), "sha256": hashlib.sha256(content).hexdigest()}
                    item = tarfile.TarInfo(name)
                    item.size, item.mode = len(content), 0o600
                    bundle.addfile(item, io.BytesIO(content))
                body = json.dumps(manifest, sort_keys=True).encode()
                item = tarfile.TarInfo("manifest.json")
                item.size, item.mode = len(body), 0o600
                bundle.addfile(item, io.BytesIO(body))
            archive.seek(0)
            # O_EXCL refuses to overwrite another backup, including symlinks.
            fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd, "wb") as encrypted:
                    age_command(["--encrypt", "--recipients-file", str(recipients_file.resolve())],
                                source=archive, output=encrypted)
            except BaseException:
                output.unlink(missing_ok=True)
                raise
    return {"format": FORMAT, "encrypted": True, "files": len(files), "authentication": "synthetic_demo_only"}


def restore_state(backup: Path, destination: Path, identity: Path) -> dict:
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise TransferError("Restore requires a new data directory; existing state will not be overwritten")
    if not identity.is_file() or identity.stat().st_mode & 0o077:
        raise TransferError("A private age identity file with mode 0600 is required")
    if backup.stat().st_size > MAX_BYTES + 4 * 1024 * 1024:
        raise TransferError("Encrypted backup exceeds the restore size limit")
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix=".fizikal-restore-", dir=destination.parent) as tmp:
        staging = Path(tmp)
        with backup.open("rb") as encrypted, tempfile.TemporaryFile() as archive:
            age_command(["--decrypt", "--identity", str(identity.resolve())], source=encrypted, output=archive)
            if archive.tell() > MAX_BYTES + 2 * 1024 * 1024:
                raise TransferError("Backup exceeds the restore size limit")
            archive.seek(0)
            seen, manifest, total = {}, None, 0
            with tarfile.open(fileobj=archive, mode="r:") as bundle:
                for item in bundle:
                    if not item.isfile() or item.name in seen or item.size < 0:
                        raise TransferError("Backup contains unsupported or repeated entries")
                    if item.name != "manifest.json" and not allowed(item.name):
                        raise TransferError("Backup contains an unsupported path")
                    total += item.size
                    if total > MAX_BYTES or len(seen) >= MAX_FILES + 1:
                        raise TransferError("Backup exceeds restore limits")
                    content = bundle.extractfile(item).read()
                    seen[item.name] = {"size": len(content), "sha256": hashlib.sha256(content).hexdigest()}
                    if item.name == "manifest.json":
                        manifest = json.loads(content)
                        continue
                    path = staging / item.name
                    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    path.write_bytes(content)
                    path.chmod(0o600)
                    validate_file(item.name, path)
            seen.pop("manifest.json", None)
            if (not isinstance(manifest, dict) or manifest.get("format") != FORMAT
                    or manifest.get("authentication") != "synthetic_demo_only"
                    or not seen or manifest.get("files") != seen):
                raise TransferError("Backup manifest or integrity check failed")
        # All decryption, authentication and validation finished before claiming the target.
        destination.mkdir(mode=0o700)  # atomic refusal if another process created it
        try:
            for name in seen:
                target = destination / name
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.link(staging / name, target)  # same filesystem, never overwrite
        except BaseException:
            # Owned private target only; keep partial data clearly non-runnable.
            (destination / ".restore-incomplete").touch(mode=0o600)
            raise
    return {"format": FORMAT, "restored_files": len(seen), "authentication": "synthetic_demo_only"}
