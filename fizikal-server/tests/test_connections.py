# Ported Arbox core: legacy DTOs, comments and fixture codes are not verified Fizikal contracts.
import asyncio
import json
from contextvars import ContextVar

import pytest

from app.provider_client import FizikalProvider, ProviderError
from app.connections import ConnectionError, Connections


def affiliation(box_id, name):
    return {"box_fk": box_id, "locations_box_fk": box_id + 100,
            "box": {"id": box_id, "name": name}}


class FakeClient(FizikalProvider):
    profiles = {}
    accounts = {}
    failures = set()
    inactive = set()

    def __init__(self, data_dir, whitelabel="Fizikal"):
        super().__init__(data_dir, whitelabel)
        self.calls = []

    async def login(self, email=None, password=None, **kwargs):
        self.email = email or self.email
        self._password = password or self._password
        self.user_id = self.accounts.get(self.whitelabel, 123)
        self._access_token = "secret-" + self.whitelabel
        self._save_creds()
        return {"id": self.user_id}

    async def profile(self):
        self.calls.append("profile")
        if self.whitelabel in self.failures:
            raise ProviderError("secret-token-and-password")
        return {"id": self.user_id, "full_name": "Person", "token": "private",
                "users_boxes": self.profiles.get(self.whitelabel, [])}

    async def memberships(self, box_id):
        self.calls.append(("memberships", box_id))
        if self.whitelabel in self.failures:
            raise ProviderError("secret")
        return [{"id": box_id * 10, "active": box_id not in self.inactive}]

    async def schedule_between(self, *args):
        return [{"brand": self.whitelabel, "box": args[0]}]

    async def book(self, *args):
        await asyncio.sleep(0)
        return {"brand": self.whitelabel}


@pytest.fixture
async def registry(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeClient, "profiles", {
        "Moveom": [affiliation(1, "Moveom")],
        "Fizikal": [affiliation(2, "Rashty")],
    })
    monkeypatch.setattr(FakeClient, "accounts", {})
    monkeypatch.setattr(FakeClient, "failures", set())
    monkeypatch.setattr(FakeClient, "inactive", set())
    legacy = FakeClient(str(tmp_path), "Moveom")
    await legacy.login("person@example.test", "top-secret")
    manager = Connections(str(tmp_path), legacy, FakeClient)
    yield manager
    await manager.close()


def brand_entry(public, whitelabel="Fizikal"):
    return next(c for c in public["connections"] if c["whitelabel"] == whitelabel)


async def test_discovery_isolated_and_explicit_enable_survives_restart(registry, tmp_path):
    original_credentials = (tmp_path / "credentials.json").read_bytes()
    public = await registry.discover()
    fizikal_companion = brand_entry(public)
    assert fizikal_companion["status"] == "connected"
    assert fizikal_companion["studios"][0]["enabled"] is False
    assert [b["box_fk"] for b in (await registry.profile())["users_boxes"]] == [1]
    registry.enable(fizikal_companion["id"], 2)
    assert [b["box_fk"] for b in (await registry.profile())["users_boxes"]] == [1, 2]
    assert (tmp_path / "credentials.json").read_bytes() == original_credentials
    assert (tmp_path / "connections.json").stat().st_mode & 0o777 == 0o600
    extra_credentials = tmp_path / "connections" / fizikal_companion["id"] / "credentials.json"
    assert extra_credentials.stat().st_mode & 0o777 == 0o600
    assert extra_credentials.parent.stat().st_mode & 0o777 == 0o700
    loaded = Connections(str(tmp_path), registry.legacy, FakeClient)
    assert loaded.for_box(1).whitelabel == "Moveom"
    assert loaded.for_box(2).whitelabel == "Fizikal"
    assert await loaded.schedule_between(2, 102, "2026-10-07", "2026-10-08") == [
        {"brand": "Fizikal", "box": 2}]
    assert "secret" not in json.dumps(public)
    assert "token" not in (tmp_path / "connections.json").read_text()
    await loaded.close()


async def test_mismatched_account_never_merged_or_enabled(registry, tmp_path):
    FakeClient.accounts["Fizikal"] = 987
    public = await registry.discover()
    fizikal_companion = brand_entry(public)
    assert fizikal_companion["status"] == "error"
    assert fizikal_companion["studios"] == []
    assert "secret" not in json.dumps(public)
    with pytest.raises(ConnectionError):
        registry.enable(fizikal_companion["id"], 2)
    assert [b["box_fk"] for b in (await registry.profile())["users_boxes"]] == [1]
    assert not (tmp_path / "connections" / fizikal_companion["id"] / "credentials.json").exists()


async def test_duplicates_keep_legacy_owner(registry):
    FakeClient.profiles["Fizikal"] = [affiliation(1, "Duplicate"), affiliation(2, "Rashty")]
    fizikal_companion = brand_entry(await registry.discover())
    assert fizikal_companion["studios"][0]["duplicate"] is True
    registry.enable(fizikal_companion["id"], 1)
    registry.enable(fizikal_companion["id"], 2)
    profile = await registry.profile()
    assert [b["box_fk"] for b in profile["users_boxes"]] == [1, 2]
    assert registry.for_box(1) is registry.legacy


async def test_temporary_error_retains_studio_and_owner(registry):
    fizikal_companion = brand_entry(await registry.discover())
    registry.enable(fizikal_companion["id"], 2)
    FakeClient.failures.add("Fizikal")
    result = brand_entry(await registry.discover())
    assert result["status"] == "error"
    assert result["studios"][0]["enabled"] is True
    assert "secret" not in json.dumps(result)
    assert [b["box_fk"] for b in (await registry.profile())["users_boxes"]] == [1, 2]
    assert registry.for_box(2).whitelabel == "Fizikal"
    with pytest.raises(ProviderError):
        await registry.memberships(2)
    # No fallback to Moveom, even while another connection is down.
    assert ("memberships", 2) not in registry.legacy.calls


async def test_bookings_follow_task_local_studio_context(registry):
    fizikal_companion = brand_entry(await registry.discover())
    registry.enable(fizikal_companion["id"], 2)
    active = ContextVar("box", default=None)
    registry.active_box_id = active.get

    async def booking(box):
        token = active.set(box)
        try:
            return await registry.book(123, 456)
        finally:
            active.reset(token)

    assert await asyncio.gather(booking(1), booking(2)) == [
        {"brand": "Moveom"}, {"brand": "Fizikal"}]
    with pytest.raises(ConnectionError):
        registry.for_box(999)


@pytest.mark.parametrize("brand", ["../outside", "Fizikal\nAuthorization: x", "", "x" * 65,
                                  "https://example.test", "../Moveom"])
async def test_header_and_path_injection_rejected(registry, brand):
    with pytest.raises(ConnectionError):
        await registry.discover(brand)


async def test_brand_names_deduplicate_case_insensitively(registry):
    await registry.discover("fizikal_companion")
    await registry.discover("moveom")
    assert len(registry.public()["connections"]) == 2


async def test_inactive_membership_cannot_enable(registry):
    FakeClient.inactive.add(2)
    fizikal_companion = brand_entry(await registry.discover())
    with pytest.raises(ConnectionError):
        registry.enable(fizikal_companion["id"], 2)


async def test_logout_erases_additional_credentials(registry, tmp_path):
    fizikal_companion = brand_entry(await registry.discover())
    registry.enable(fizikal_companion["id"], 2)
    registry.clear_creds()
    assert not registry.configured
    assert not (tmp_path / "connections.json").exists()
    assert not list((tmp_path / "connections").rglob("credentials.json"))


async def test_profile_identity_mismatch_retains_display_but_blocks_routing(registry, monkeypatch):
    fizikal_companion = brand_entry(await registry.discover())
    registry.enable(fizikal_companion["id"], 2)
    client = registry.for_box(2)

    async def wrong_profile():
        return {"id": 999, "users_boxes": [affiliation(3, "Wrong account")]}

    monkeypatch.setattr(client, "profile", wrong_profile)
    public = brand_entry(await registry.discover())
    assert public["status"] == "error"
    assert [s["id"] for s in public["studios"]] == [2]
    with pytest.raises(ConnectionError):
        registry.for_box(2)
    registry.active_box_id = lambda: 2
    assert registry.authenticated is False
    assert registry.whitelabel == "Fizikal"
    assert [b["box_fk"] for b in (await registry.profile())["users_boxes"]] == [1, 2]


async def test_manifest_from_another_account_is_not_reused(registry, tmp_path):
    fizikal_companion = brand_entry(await registry.discover())
    registry.enable(fizikal_companion["id"], 2)
    other_legacy = FakeClient(str(tmp_path), "Moveom")
    other_legacy.user_id = 456
    other = Connections(str(tmp_path), other_legacy, FakeClient)
    assert len(other.public()["connections"]) == 1
    assert other.public()["studio_count"] == 0


async def test_connection_count_is_bounded(registry):
    await registry.discover()
    for number in range(6):
        await registry.discover(f"Brand{number}")
    assert len(registry.public()["connections"]) == 8
    with pytest.raises(ConnectionError):
        await registry.discover("BrandTooMany")
    assert len(registry.public()["connections"]) == 8
