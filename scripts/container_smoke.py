#!/usr/bin/env python3
"""Exercise a fresh demo container; --resume verifies state after its restart.

Execute inside the container. Never prints the server key or private records.
Refuses live providers. No external notifications or calendar accounts are used.
"""
import argparse
from datetime import date, timedelta
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"
NOTE = "synthetic release container journal"
RULE = "synthetic release container rule"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


class LocalAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attributes):
        data = dict(attributes)
        value = data.get("src") if tag == "script" else data.get("href") if tag == "link" else None
        if value and value.startswith("/") and not value.startswith("//"):
            self.paths.append(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--version")
    parser.add_argument("--revision")
    args = parser.parse_args()
    key, studio = None, None

    def call(path, method="GET", body=None, *, authenticated=True, status=200, raw=False):
        headers = {}
        if authenticated and key:
            headers["X-Api-Key"] = key
        if studio is not None and path != "/api/studios/select":
            headers["X-Fizikal-Studio-Id"] = str(studio)
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = Request(BASE + path, data=data, method=method, headers=headers)
        try:
            response = urlopen(request, timeout=60)
        except HTTPError as error:
            check(error.code == status, f"Unexpected HTTP status for {method} {urlsplit(path).path}: {error.code}")
            return None
        with response:
            check(response.status == status, "Unexpected success status")
            content = response.read()
        return content if raw else json.loads(content)

    for attempt in range(60):
        try:
            health = call("/api/health", authenticated=False)
            break
        except (URLError, TimeoutError):
            time.sleep(0.5)
    else:
        raise AssertionError("Container did not become ready")
    check(health["provider"]["mode"] == "demo" and not health["provider"]["live_available"], "Demo provider required")
    check(os.getuid() == 65534, "Runtime must use the unprivileged image user")
    if args.version:
        check(health["version"].lstrip("v") == args.version.lstrip("v"), "Image version mismatch")
    if args.revision:
        check(health["revision"] == args.revision, "Image revision mismatch")
    call("/api/summary", authenticated=False, status=401)
    call("/api/settings", authenticated=False, status=401)

    if args.resume:
        check(health["configured"], "Configuration was not persisted")
        # This is our demo server's locally generated key, never native-app state.
        key = json.loads((Path(os.environ.get("DATA_DIR", "/data")) / "settings.json").read_text())["api_key"]
    else:
        check(not health["configured"], "Fresh data volume required")
        key = call("/api/setup", "POST", {})["api_key"]
        call("/api/setup", "POST", {}, status=409)
    call("/api/refresh", "POST", {})
    studios = call("/api/studios")["studios"]
    check(len(studios) == 2, "Both demo clubs must be available")
    studio = studios[0]["id"]
    call("/api/studios/select", "POST", {"studio_id": studio})
    call("/api/memberships/refresh", "POST", {})
    pages = ["/", "/schedule", "/mine", "/automations", "/journal", "/system", "/settings", "/view", "/feedback"]
    for path in pages:
        html = call(path, raw=True)
        assets = LocalAssets(); assets.feed(html.decode())
        for asset in assets.paths:
            check(bool(call(asset, raw=True)), "Empty static asset")
    journal = call("/api/journal")["entries"]
    check(bool(journal), "Past demo training history is missing")
    if args.resume:
        check(any(entry.get("notes") == NOTE for entry in journal), "Journal was not persisted")
        check(any(rule["name"] == RULE for rule in call("/api/rules")["rules"]), "Automation was not persisted")
        print(json.dumps({"phase": "restart", "provider": "demo", "persistent_state": True, "clubs": len(studios)}))
        return

    future = date.today() + timedelta(days=1)
    query = urlencode({"date_from": future.isoformat(), "date_to": (future + timedelta(days=3)).isoformat()})
    rows = call("/api/schedule?" + query)["sessions"]
    row = next(row for row in rows if row["category_name"] == "יוגה" and row["booking_option"] == "insertScheduleUser")
    schedule_id = row["schedule_id"]
    check(call("/api/book", "POST", {"schedule_id": schedule_id})["ok"], "Demo booking failed")
    booked = next(row for row in call("/api/me")["sessions"] if row["schedule_id"] == schedule_id)
    check(booked["user_booked"] is not None, "Booking not reflected in My sessions")
    roster = call(f"/api/schedule/{schedule_id}/attendees")
    check(roster["status"] == "available", "Demo roster is unavailable")
    export = call(f"/api/calendar/export?schedule_id={schedule_id}")
    check("BEGIN:VEVENT" in export["ics"], "Calendar export is invalid")
    preview = call(f"/api/schedule/{schedule_id}/cancellation")
    call("/api/cancel", "POST", {"schedule_id": schedule_id, "booking_id": preview["booking_id"],
        "late_cancel": preview["late_cancel"], "reason_code": "work"})
    waiting = next(row for row in rows if row["booking_option"] == "insertStandby")
    call("/api/standby", "POST", {"schedule_id": waiting["schedule_id"]})
    preview = call(f'/api/schedule/{waiting["schedule_id"]}/cancellation')
    check(preview["standby"], "Waitlist entry was not recorded")
    call("/api/cancel", "POST", {"schedule_id": waiting["schedule_id"], "booking_id": preview["booking_id"],
        "late_cancel": False, "reason_code": "work"})
    call(f'/api/journal/{journal[0]["schedule_id"]}', "PUT", {"notes": NOTE})
    call("/api/rules", "POST", {"name": RULE, "enabled": False, "mode": "notify"})
    studio = studios[1]["id"]
    call("/api/studios/select", "POST", {"studio_id": studio})
    other = call("/api/journal")["entries"]
    check(all(entry.get("notes") != NOTE for entry in other), "Journal crossed club boundaries")
    print(json.dumps({"phase": "fresh", "provider": "demo", "clubs": len(studios), "pages": len(pages),
        "booking": True, "cancel": True, "waitlist": True, "attendees": True, "calendar": True,
        "journal": True, "automation": True, "club_isolation": True}))


if __name__ == "__main__":
    main()
