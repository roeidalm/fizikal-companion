"""Real encrypted round trips for our own state, including committed SQLite WAL."""
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tarfile

import pytest
from fastapi.testclient import TestClient

from holmes_companion.runtime_lock import StateInUse, exclusive_state
from holmes_companion.state_transfer import TransferError, export_state, restore_state


@pytest.fixture
def encryption(tmp_path):
    if not shutil.which("age") or not shutil.which("age-keygen"):
        pytest.fail("State transfer checks require age and age-keygen")
    identity = tmp_path / "backup.agekey"
    subprocess.run(["age-keygen", "-o", str(identity)], capture_output=True, check=True)
    public = subprocess.run(["age-keygen", "-y", str(identity)], capture_output=True, check=True).stdout
    recipients = tmp_path / "backup.recipient"
    recipients.write_bytes(public)
    return identity, recipients


def data_directory(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "settings.json").write_text(json.dumps({"api_key": "synthetic-backup-test-token", "timezone": "Asia/Jerusalem"}))
    (source / "credentials.json").write_text(json.dumps({"mode": "demo", "configured": True,
        "whitelabel": "Fizikal", "user_id": 1}))
    (source / "demo-state.json").write_text(json.dumps({"ids": {}, "occurrences": {}}))
    return source


def test_encrypted_roundtrip_preserves_committed_wal_settings_and_private_modes(tmp_path, encryption):
    identity, recipients = encryption
    source = data_directory(tmp_path)
    with sqlite3.connect(source / "fizikal_companion.db") as database:
        database.execute("PRAGMA journal_mode=WAL")
        database.execute("CREATE TABLE journal (club INTEGER, note TEXT)")
        database.execute("INSERT INTO journal VALUES (202, 'synthetic journal entry')")
        database.commit()
        backup = tmp_path / "state.age"
        result = export_state(source, backup, recipients)
        assert result["encrypted"]
        assert b"synthetic journal entry" not in backup.read_bytes()
        assert b"synthetic-backup-test-token" not in backup.read_bytes()
        target = tmp_path / "other-host" / "data"
        restore_state(backup, target, identity)
    with sqlite3.connect(target / "fizikal_companion.db") as restored:
        assert restored.execute("SELECT club,note FROM journal").fetchall() == [(202, "synthetic journal entry")]
    assert json.loads((target / "settings.json").read_text()) == json.loads((source / "settings.json").read_text())
    assert target.stat().st_mode & 0o777 == 0o700
    assert backup.stat().st_mode & 0o777 == 0o600
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in target.rglob("*") if path.is_file())


def test_export_refuses_running_server_and_second_server_is_refused(tmp_path, encryption, monkeypatch):
    from app import main
    identity, recipients = encryption
    source = data_directory(tmp_path)
    monkeypatch.setattr(main, "DATA_DIR", str(source))
    # Start with a fresh configuration; the test is about actual lifespan ownership.
    (source / "credentials.json").unlink()
    with TestClient(main.app):
        with pytest.raises(StateInUse):
            export_state(source, tmp_path / "state.age", recipients)
        with pytest.raises(StateInUse):
            with exclusive_state(source):
                pass
    assert not (tmp_path / "state.age").exists()
    assert export_state(source, tmp_path / "state.age", recipients)["encrypted"]


@pytest.mark.parametrize("change", ["corruption", "wrong_key"])
def test_decryption_failure_never_creates_destination(tmp_path, encryption, change):
    identity, recipients = encryption
    backup = tmp_path / "state.age"
    export_state(data_directory(tmp_path), backup, recipients)
    if change == "corruption":
        raw = bytearray(backup.read_bytes()); raw[-1] ^= 1; backup.write_bytes(raw)
    else:
        identity = tmp_path / "different.agekey"
        subprocess.run(["age-keygen", "-o", str(identity)], capture_output=True, check=True)
    target = tmp_path / "restored"
    with pytest.raises(TransferError):
        restore_state(backup, target, identity)
    assert not target.exists()


def test_existing_backup_and_destination_are_never_overwritten(tmp_path, encryption):
    identity, recipients = encryption
    source = data_directory(tmp_path)
    backup = tmp_path / "state.age"
    export_state(source, backup, recipients)
    previous = backup.read_bytes()
    with pytest.raises(FileExistsError):
        export_state(source, backup, recipients)
    assert backup.read_bytes() == previous
    target = tmp_path / "existing"
    target.mkdir()
    (target / "keep.txt").write_text("untouched")
    with pytest.raises(TransferError):
        restore_state(backup, target, identity)
    assert (target / "keep.txt").read_text() == "untouched"


def test_application_reopens_on_other_data_directory_with_same_key_journal_and_rules(tmp_path, encryption, monkeypatch):
    from app import main
    identity, recipients = encryption
    source, target = tmp_path / "first-host", tmp_path / "second-host"
    monkeypatch.setattr(main, "DATA_DIR", str(source))
    with TestClient(main.app) as client:
        response = client.post("/api/setup", json={})
        assert response.status_code == 200
        headers = {"X-Api-Key": response.json()["api_key"]}
        client.portal.call(client.app.state.syncer.window_sync)
        entries = client.get("/api/journal", headers=headers).json()["entries"]
        schedule_id = entries[0]["schedule_id"]
        assert client.put(f"/api/journal/{schedule_id}", headers=headers,
                          json={"notes": "synthetic migrated journal"}).status_code == 200
        assert client.post("/api/rules", headers=headers, json={"name": "synthetic migration rule",
                          "mode": "notify", "enabled": False}).status_code == 200
        studio_ids = [s["id"] for s in client.get("/api/studios", headers=headers).json()["studios"]]
    backup = tmp_path / "state.age"
    export_state(source, backup, recipients)
    restore_state(backup, target, identity)
    monkeypatch.setattr(main, "DATA_DIR", str(target))
    with TestClient(main.app) as client:
        assert client.get("/api/health").json()["configured"] is True
        assert client.get("/api/settings", headers=headers).status_code == 200
        assert [s["id"] for s in client.get("/api/studios", headers=headers).json()["studios"]] == studio_ids
        entries = client.get("/api/journal", headers=headers).json()["entries"]
        assert any(e.get("notes") == "synthetic migrated journal" for e in entries)
        rules = client.get("/api/rules", headers=headers).json()["rules"]
        assert any(r["name"] == "synthetic migration rule" for r in rules)


@pytest.mark.parametrize("change", ["native_credentials", "native_storage", "link"])
def test_native_auth_unknown_files_and_symlinks_are_not_exported(tmp_path, encryption, change):
    identity, recipients = encryption
    source = data_directory(tmp_path)
    if change == "native_credentials":
        (source / "credentials.json").write_text(json.dumps({"mode": "live", "access_token": "synthetic-not-exportable"}))
    elif change == "native_storage":
        (source / "keychain.dat").write_text("synthetic-non-companion-data")
    else:
        (source / "linked.json").symlink_to(source / "settings.json")
    backup = tmp_path / "state.age"
    with pytest.raises(TransferError):
        export_state(source, backup, recipients)
    assert not backup.exists()


def test_traversal_and_links_inside_encrypted_archive_are_rejected(tmp_path, encryption):
    identity, recipients = encryption
    for name, kind in [("../outside.txt", tarfile.REGTYPE), ("settings.json", tarfile.SYMTYPE)]:
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as bundle:
            member = tarfile.TarInfo(name)
            member.type = kind
            if kind == tarfile.REGTYPE:
                member.size = 3; bundle.addfile(member, io.BytesIO(b"bad"))
            else:
                member.linkname = "../outside.txt"; bundle.addfile(member)
        backup = tmp_path / "invalid.age"
        result = subprocess.run(["age", "-R", str(recipients)], input=archive.getvalue(), capture_output=True, check=True)
        backup.write_bytes(result.stdout)
        target = tmp_path / "target"
        with pytest.raises(TransferError):
            restore_state(backup, target, identity)
        assert not target.exists()
        assert not (tmp_path / "outside.txt").exists()
