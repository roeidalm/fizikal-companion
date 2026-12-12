"""Provider boundary for the ported application, currently synthetic only.

The application DTOs retain the original core's vocabulary. They are NOT native
Fizikal response schemas. Native references and request plans stay separate.
No method in this module performs a network request. Live mode fails closed.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from holmes_companion.models import MembershipRef, OccurrenceRef
from holmes_companion.requests import registration_plan


class ProviderError(Exception):
    """Canonical application refusal; legacy named codes are demo/core codes."""

    def __init__(self, message: str, status: int | None = None, body: Any = None,
                 transient: bool = False):
        super().__init__(message)
        self.status, self.body = status, body
        self.transient = transient or (status is not None and status >= 500)

    def messages(self) -> list[dict]:
        err = self.body.get("error") if isinstance(self.body, dict) else None
        messages = err.get("messageToUser") if isinstance(err, dict) else None
        return [m for m in messages if isinstance(m, dict) and m.get("name")] if isinstance(messages, list) else []

    def message(self, name: str) -> dict:
        return next((m for m in self.messages() if m["name"] == name), {})

    def timing_only(self) -> bool:
        error = self.body.get("error") if isinstance(self.body, dict) else None
        messages = error.get("messageToUser") if isinstance(error, dict) else None
        return bool(self.status == 425 and not self.transient and isinstance(messages, list)
                    and messages and all(isinstance(m, dict)
                    and m.get("name") == "registerScheduleDisabled"
                    and isinstance(m.get("value"), dict)
                    and type(m["value"].get("hours")) in (int, float)
                    and 0 < m["value"]["hours"] < float("inf") for m in messages))

    def error_name(self) -> str | None:
        return next(iter(self.messages()), {}).get("name")

    def error_value(self) -> dict:
        value = next(iter(self.messages()), {}).get("value")
        return value if isinstance(value, dict) else {}


class ProviderAuthError(ProviderError):
    pass


class ScopedIds:
    """Durable JS-safe local IDs; account/club/native tuple are all significant."""

    def __init__(self, records: dict):
        self.records = records

    def get(self, *reference: Any) -> int:
        key = json.dumps(reference, ensure_ascii=False, separators=(",", ":"))
        candidate = int.from_bytes(hashlib.sha256(key.encode()).digest()[:6], "big") or 1
        previous = self.records.get(str(candidate))
        if previous is not None and previous != list(reference):
            raise ProviderError("Local provider identity collision; manual repair required")
        self.records[str(candidate)] = list(reference)
        return candidate


class FizikalProvider:
    """Synthetic account with two independent clubs and persistent local changes.

    Prices, limits, windows, statuses and identifiers below are invented demo
    policy. Real tokens, attestation, company IDs and phone numbers are absent.
    """

    def __init__(self, data_dir: str, whitelabel: str = "Fizikal"):
        if os.environ.get("FIZIKAL_MODE", "demo") != "demo":
            raise ProviderAuthError("Live Fizikal integration requires a supported authenticated contract")
        self._data_dir = data_dir
        self._whitelabel = whitelabel
        self.email = self._password = self._access_token = None
        self.user_id = None
        self._state = {"ids": {}, "occurrences": {}, "mutations": [], "lateCancellation": [],
                       "anchor": date.today().isoformat()}
        path = Path(data_dir) / "demo-state.json"
        if path.exists():
            self._state.update(json.loads(path.read_text()))
        self.ids = ScopedIds(self._state["ids"])
        self._load_creds()

    @property
    def _creds_path(self) -> str:
        # Compatibility filename for the ported connection registry; no secret values.
        return str(Path(self._data_dir) / "credentials.json")

    def _write(self, path: str | Path, value: dict) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_suffix(path.suffix + ".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, ensure_ascii=False)
        os.replace(temporary, path)

    def _save_creds(self) -> None:
        self._write(self._creds_path, {"mode": "demo", "configured": bool(self.email and self._password),
                    "whitelabel": self.whitelabel, "user_id": self.user_id})

    def _load_creds(self) -> None:
        try:
            value = json.loads(Path(self._creds_path).read_text())
        except (FileNotFoundError, ValueError):
            return
        if value.get("mode") != "demo":
            raise ProviderAuthError("Only explicitly synthetic demo state can be loaded")
        self._whitelabel = value.get("whitelabel", self.whitelabel)
        if value.get("configured"):
            self.email, self._password = "demo@example.invalid", "synthetic-demo"
            self.user_id = value.get("user_id", 1)
            self._access_token = "synthetic-local-session"

    @property
    def configured(self) -> bool:
        return bool(self.email and self._password)

    @property
    def authenticated(self) -> bool:
        return bool(self._access_token)

    @property
    def whitelabel(self) -> str:
        return self._whitelabel

    def clear_creds(self) -> None:
        self.email = self._password = self._access_token = self.user_id = None
        Path(self._creds_path).unlink(missing_ok=True)

    async def close(self) -> None:
        pass

    async def login(self, email=None, password=None, whitelabel=None, **kwargs) -> dict:
        self._whitelabel = whitelabel or self.whitelabel
        self.email, self._password = "demo@example.invalid", "synthetic-demo"
        self._access_token, self.user_id = "synthetic-local-session", 1
        self._save_creds()
        return {"id": self.user_id}

    def _clubs(self) -> list[dict]:
        clubs = [{"id": 101, "name": "Holmes Place · הדגמה", "location": 1101},
                 {"id": 202, "name": "קאנטרי העלייה · הדגמה", "location": 1202}]
        label = self.whitelabel.casefold()
        if "holmes" in label:
            return clubs[:1]
        if "country" in label or "קאנטרי" in label:
            return clubs[1:]
        return clubs

    def _club(self, club_id: int) -> dict:
        club = next((c for c in self._clubs() if c["id"] == club_id), None)
        if club is None:
            raise ProviderError("Club is outside this demo connection", status=403)
        return club

    async def profile(self) -> dict:
        return {"id": self.user_id, "full_name": "חשבון הדגמה", "email": self.email,
                "users_boxes": [{"box_fk": c["id"], "locations_box_fk": c["location"],
                    "box": {"id": c["id"], "name": c["name"], "address": "כתובת מדומה"},
                    "locations_box": {"id": c["location"]}, "rolesArray": ["member"]}
                    for c in self._clubs()]}

    def _member(self, club_id: int, number=1) -> int:
        return self.ids.get("demo-account", club_id, "membership", number, 10 + number)

    async def memberships(self, box_id: int) -> list[dict]:
        club = self._club(box_id)
        anchor = date.fromisoformat(self._state["anchor"])
        for day in (anchor - timedelta(days=1), anchor + timedelta(days=1)):
            self._make_occurrence(club, day, 0)
        today = date.today()
        members = []
        for n, title, total in [(1, "מנוי חודשי מדומה", 12), (2, "כרטיסייה מדומה", 6)]:
            mid = self._member(box_id, n)
            consumed = sum(1 for row in self._state["occurrences"].values()
                           if row.get("_selected_membership_id") == mid and row.get("user_booked"))
            consumed += sum(1 for row in self._state["lateCancellation"]
                            if row.get("membership_user_fk") == mid)
            members.append({"id": mid, "active": True,
                "start": today.replace(day=1).isoformat(),
                "end": ((today.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)).isoformat(),
                "sessions_left": total - consumed, "sessions_on_purchase": total,
                "membership_types": {"id": self.ids.get("demo-account", box_id, "type", n),
                    "name": title, "price": 0, "extra_enable_registration_time": 0,
                    "is_recurring_payment": n == 1}})
        self._save_state()
        return members

    async def membership_details(self, type_id: int, location_id: int) -> dict:
        club = next((c for c in self._clubs() if c["location"] == location_id), None)
        if not club or not any(type_id == self.ids.get("demo-account", club["id"], "type", n) for n in (1, 2)):
            raise ProviderError("Unknown demo membership type", status=404)
        return {"limitations": [{"header": "Available classes", "values": ["פילאטיס", "יוגה", "אימון כוח", "ספינינג"]},
            {"header": "Frequency limitations", "values": ["Up to 12 sessions per month"]}],
            "policy_source": "synthetic_demo"}

    def _save_state(self) -> None:
        self._write(Path(self._data_dir) / "demo-state.json", self._state)

    def _make_occurrence(self, club: dict, day: date, slot: int) -> dict:
        native_id = 500 + slot  # deliberately repeats across dates and clubs
        sid = self.ids.get("demo-account", club["id"], "occurrence", native_id, day.isoformat())
        current = self._state["occurrences"].get(str(sid))
        if current:
            start = datetime.fromisoformat(f'{current["date"]}T{current["time"]}')
            current["booking_option"] = ("past" if start <= datetime.now() else
                "cancelScheduleUser" if current.get("user_booked") else
                "cancelWaitList" if current.get("user_in_standby") else
                "insertStandby" if current["free"] <= 0 else "insertScheduleUser")
            return current
        hour, title, capacity = [(7, "פילאטיס", 16), (10, "יוגה", 20),
                                  (18, "אימון כוח", 12), (20, "ספינינג", 8)][slot]
        full = slot == 2 and day.day % 2 == 0
        # One booking tomorrow and one past session per club support full journal flows.
        anchor = date.fromisoformat(self._state["anchor"])
        seeded = slot == 0 and day in (anchor - timedelta(days=1), anchor + timedelta(days=1))
        bid = self.ids.get("demo-account", club["id"], "registration", sid) if seeded else None
        member = self._member(club["id"]) if seeded else None
        row = {"id": sid, "box_fk": club["id"], "locations_box_fk": club["location"],
               "date": day.isoformat(), "time": f"{hour:02}:00:00", "end_time": f"{hour+1:02}:00:00",
               "coach": {"id": 900 + slot, "first_name": "מדריך", "last_name": f"הדגמה {slot+1}"},
               "box_categories": {"id": self.ids.get("demo-account", club["id"], "category", slot),
                    "name": title, "category_color": ["#3b82f6", "#8b5cf6", "#f59e0b", "#06b6d4"][slot]},
               "series": {"id": self.ids.get("demo-account", club["id"], "series", slot),
                    "series_name": title, "block_registration_time": 0},
               "max_users": capacity, "registered": capacity if full else 5 + int(seeded),
               "free": 0 if full else capacity - 5 - int(seeded), "stand_by": int(full),
               "user_booked": bid, "user_in_standby": None, "stand_by_position": None,
               "booking_option": ("past" if datetime.combine(day, datetime.min.time()).replace(hour=hour) <= datetime.now()
                                  else "cancelScheduleUser" if seeded else "insertStandby" if full else "insertScheduleUser"),
               "enable_registration_time": 168, "disable_cancellation_time": 4,
               "_selected_membership_id": member,
               "schedule_user": [{"schedule_user_id": bid, "membership_user_fk": member}] if seeded else [],
               "booked_users": [{"id": 1, "full_name": "משתתף מדומה א׳"}, {"id": 2, "full_name": "משתתף מדומה ב׳"}],
               "_native_ref": {"classId": native_id, "classDate": day.isoformat(), "club": club["id"]},
               "_policy_source": "synthetic_demo"}
        self._state["occurrences"][str(sid)] = row
        return row

    async def schedule_between(self, box_id: int, location_id: int, start_date: str, end_date: str) -> list[dict]:
        club = self._club(box_id)
        if location_id != club["location"]:
            raise ProviderError("Wrong demo location", status=409)
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if not 0 <= (end - start).days <= 366:
            raise ProviderError("Invalid schedule range")
        result = [self._make_occurrence(club, start + timedelta(days=i), slot)
                  for i in range((end - start).days + 1) for slot in range(4)]
        self._save_state()
        return copy.deepcopy(result)

    async def membership_schedules(self, membership_id: int) -> dict:
        today = date.today().isoformat()
        rows = [copy.deepcopy(r) for r in self._state["occurrences"].values()
                if r.get("_selected_membership_id") == membership_id and r.get("user_booked")]
        for row in rows:
            row.update(membership_user_fk=membership_id, box_category_fk=row["box_categories"]["id"])
        return {"past": [r for r in rows if r["date"] < today],
                "future": [r for r in rows if r["date"] >= today],
                "lateCancellation": copy.deepcopy([r for r in self._state["lateCancellation"]
                    if r.get("membership_user_fk") == membership_id])}

    async def feed(self) -> dict:
        return {"boxMessage": [], "standbyEntranceApproval": [], "scheduleUserStatus": {"results": {}}}

    async def booked_dates(self, location_id: int, start_date: str, end_date: str) -> list[str]:
        return sorted({r["date"] for r in self._state["occurrences"].values()
            if r["locations_box_fk"] == location_id and start_date <= r["date"] <= end_date and r.get("user_booked")})

    def _row(self, schedule_id: int) -> dict:
        row = self._state["occurrences"].get(str(schedule_id))
        if not row:
            raise ProviderError("Unknown local occurrence", status=404)
        self._club(row["box_fk"])
        return row

    async def book(self, schedule_id: int, membership_user_id: int) -> dict:
        row = self._row(schedule_id)
        if membership_user_id not in {m["id"] for m in await self.memberships(row["box_fk"])}:
            raise ProviderError("Membership belongs to another club", status=403)
        if row.get("user_booked"):
            if membership_user_id != row.get("_selected_membership_id"):
                raise ProviderError("Already registered with another membership", status=409)
            return copy.deepcopy(row)
        start = datetime.fromisoformat(f'{row["date"]}T{row["time"]}')
        if datetime.now() < start - timedelta(hours=row["enable_registration_time"]):
            raise ProviderError("Demo registration is not open", status=425, body={"error": {"messageToUser": [
                {"name": "registerScheduleDisabled", "value": {"hours": row["enable_registration_time"]}}]}})
        if start <= datetime.now() or row["free"] <= 0:
            raise ProviderError("Demo occurrence is unavailable", status=409)
        row["_booking_cycle"] = row.get("_booking_cycle", 0) + 1
        row["user_booked"] = self.ids.get("demo-account", row["box_fk"], "registration", schedule_id, row["_booking_cycle"])
        row["_selected_membership_id"] = membership_user_id
        row["schedule_user"] = [{"schedule_user_id": row["user_booked"], "membership_user_fk": membership_user_id}]
        row["free"] -= 1
        row["registered"] += 1
        row["booking_option"] = "cancelScheduleUser"
        self._state["mutations"].append({"operation": "book", "schedule_id": schedule_id, "mode": "demo"})
        self._save_state()
        return copy.deepcopy(row)

    async def check_late_cancel(self, schedule_id: int) -> bool:
        result = await self._demo_call("cancellation_preview", {"schedule_id": schedule_id})
        if type(result) is not bool:
            raise ProviderError("Unexpected synthetic cancellation eligibility")
        return result

    async def cancel(self, schedule_user_id: int, schedule_id: int, late_cancel: bool = False) -> dict:
        return await self._demo_call("cancel", {"schedule_user_id": schedule_user_id,
                                     "schedule_id": schedule_id, "late_cancel": late_cancel})

    async def _demo_call(self, operation: str, payload: dict) -> Any:
        """Local domain dispatch, not an HTTP client or native status translation."""
        row = self._row(payload["schedule_id"])
        start = datetime.fromisoformat(f'{row["date"]}T{row["time"]}')
        free = datetime.now() < start - timedelta(hours=row["disable_cancellation_time"])
        if operation == "cancellation_preview":
            return free
        if operation != "cancel":
            raise ProviderError("Unknown demo operation")
        if not row.get("user_booked") or row["user_booked"] != payload["schedule_user_id"]:
            raise ProviderError("Registration changed", status=409)
        if not free and not payload.get("late_cancel"):
            raise ProviderError("Explicit late cancellation acknowledgement required", status=409)
        if not free:
            history = copy.deepcopy(row)
            history["membership_user_fk"] = row["_selected_membership_id"]
            self._state["lateCancellation"].append(history)
        row.update(user_booked=None, _selected_membership_id=None, schedule_user=[], booking_option="insertScheduleUser")
        row["free"] += 1
        row["registered"] -= 1
        self._save_state()
        return copy.deepcopy(row)

    async def join_standby(self, schedule_id: int, membership_user_id: int) -> dict:
        row = self._row(schedule_id)
        if membership_user_id not in {m["id"] for m in await self.memberships(row["box_fk"])}:
            raise ProviderError("Membership belongs to another club", status=403)
        if row["user_booked"]:
            raise ProviderError("Already registered", status=409)
        row["user_in_standby"] = self.ids.get("demo-account", row["box_fk"], "waitlist", schedule_id)
        row.update(stand_by_position=2, booking_option="cancelWaitList", _selected_membership_id=membership_user_id)
        self._save_state()
        return copy.deepcopy(row)

    async def leave_standby(self, schedule_stand_by_id: int) -> dict:
        row = next((r for r in self._state["occurrences"].values() if r.get("user_in_standby") == schedule_stand_by_id), None)
        if row is None:
            raise ProviderError("Unknown waitlist record", status=404)
        row.update(user_in_standby=None, stand_by_position=None, booking_option="insertScheduleUser")
        self._save_state()
        return copy.deepcopy(row)

    def native_registration_plan(self, schedule_id: int, membership_id: int, *, seat_id=None):
        """Build only; execution remains disabled. Native context must be verified later."""
        row = self._row(schedule_id)
        member = self._state["ids"].get(str(membership_id))
        if not member or member[:3] != ["demo-account", row["box_fk"], "membership"]:
            raise ProviderError("Membership belongs to another club", status=403)
        native = row["_native_ref"]
        return registration_plan(OccurrenceRef(native["classId"], native["classDate"]),
                             MembershipRef(member[3], member[4]), seat_id=seat_id)
