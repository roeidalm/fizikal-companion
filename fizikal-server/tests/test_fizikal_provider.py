"""Integration checks for the replacement boundary, independent of legacy mocks."""
from datetime import date, timedelta
from pathlib import Path
import json
import socket

import pytest
from fastapi.testclient import TestClient

from app import main
from app.provider_client import FizikalProvider, ProviderError, ProviderAuthError, ScopedIds
from app.sync import Syncer
from app.store import Store
from app.settings import Settings
from app.membership_policy import MembershipPolicy


@pytest.fixture(autouse=True)
def no_external_connections(monkeypatch):
    def reject(*args, **kwargs):
        raise AssertionError("Provider integration tests must not open network connections")
    monkeypatch.setattr(socket.socket, "connect", reject)


async def test_native_occurrence_and_membership_ids_are_scoped_and_persist(tmp_path):
    provider = FizikalProvider(str(tmp_path))
    await provider.login()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    following = (date.today() + timedelta(days=2)).isoformat()
    a = await provider.schedule_between(101, 1101, tomorrow, following)
    b = await provider.schedule_between(202, 1202, tomorrow, following)
    assert len({r["id"] for r in a + b}) == 16
    assert all(0 < r["id"] < 2 ** 53 for r in a + b)
    assert a[0]["_native_ref"]["classId"] == b[0]["_native_ref"]["classId"]
    assert a[0]["id"] != b[0]["id"] != a[4]["id"]
    ma, mb = (await provider.memberships(101))[0], (await provider.memberships(202))[0]
    with pytest.raises(ProviderError, match="another club"):
        await provider.book(a[1]["id"], mb["id"])
    plan = provider.native_registration_plan(a[1]["id"], ma["id"])
    assert plan.url.startswith("https://api.fizikal.co.il/app/v1/classes/registration/add?")
    assert dict(plan.parameters)["classId"] == a[1]["_native_ref"]["classId"]
    restored = FizikalProvider(str(tmp_path))
    assert (await restored.schedule_between(101, 1101, tomorrow, following))[1]["id"] == a[1]["id"]
    with pytest.raises(ProviderError):
        ScopedIds({str(ScopedIds({}).get("one")): ["different"]}).get("one")


async def test_real_core_can_reconcile_demo_memberships_and_booking_cycles(tmp_path):
    provider = FizikalProvider(str(tmp_path))
    await provider.login(email="do-not-store@example.invalid", password="synthetic-do-not-store")
    settings = Settings(str(tmp_path))
    store = Store(str(tmp_path / "test.db"))
    await store.open()
    try:
        sync = Syncer(provider, store, settings=settings)
        await sync.window_sync()
        policies = MembershipPolicy(store, provider, sync)
        members = await store.get_meta("memberships")
        await policies.refresh(members)
        for member in members:
            groups = await provider.membership_schedules(member["id"])
            await store.reconcile_membership_history(member["id"], groups)
            assert (await policies.get(member))["state"] == "ready"
        day = (date.today() + timedelta(days=2)).isoformat()
        row = (await provider.schedule_between(101, 1101, day, day))[1]
        mid = members[0]["id"]
        initial = (await provider.memberships(101))[0]["sessions_left"]
        first = await provider.book(row["id"], mid)
        assert (await provider.memberships(101))[0]["sessions_left"] == initial - 1
        assert await provider.check_late_cancel(row["id"]) is True
        await provider.cancel(first["user_booked"], row["id"])
        assert (await provider.memberships(101))[0]["sessions_left"] == initial
        second = await provider.book(row["id"], mid)
        assert second["user_booked"] != first["user_booked"]
        with pytest.raises(ProviderError, match="changed"):
            await provider.cancel(first["user_booked"], row["id"])
        assert "synthetic-do-not-store" not in Path(provider._creds_path).read_text()
        assert Path(provider._creds_path).stat().st_mode & 0o777 == 0o600
    finally:
        await store.close()


def test_live_mode_refuses_to_start_without_supported_contract(tmp_path, monkeypatch):
    monkeypatch.setenv("FIZIKAL_MODE", "live")
    with pytest.raises(ProviderAuthError, match="supported authenticated contract"):
        FizikalProvider(str(tmp_path))


def test_full_application_bootstrap_keeps_key_private_and_persists_two_clubs(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA_DIR", str(tmp_path))
    with TestClient(main.app) as client:
        health = client.get("/api/health").json()
        assert health["provider"] == {"mode": "demo", "live_available": False,
            "blocking_requirements": ["supported_authentication", "verified_response_contract"]}
        assert "api_key" not in health
        assert client.get("/api/summary").status_code == 401
        response = client.post("/api/setup", json={})
        assert response.status_code == 200
        key = response.json()["api_key"]
        assert client.post("/api/setup", json={}).status_code == 409
        assert client.get("/api/settings", headers={"X-Api-Key": key}).status_code == 200
        assert client.get("/api/settings", headers={"X-Api-Key": "wrong"}).status_code == 401
    with TestClient(main.app) as client:
        assert client.get("/api/health").json()["configured"] is True
        assert json.loads((tmp_path / "credentials.json").read_text())["mode"] == "demo"
