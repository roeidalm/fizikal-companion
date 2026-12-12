#!/usr/bin/env python3
"""Check publishable files/history. Findings contain locations, never matched values.

This is a bounded heuristic review, not a guarantee that arbitrary PII is absent.
Ignored runtime files are excluded from publication; history is checked separately.
"""

from __future__ import annotations

import argparse
import hashlib
import fnmatch
import json
import re
import subprocess
from pathlib import Path

RULES = {
    "age_identity": re.compile(r"\bAGE-SECRET-KEY-1[0-9A-Z]{20,}\b"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "service_token": re.compile(r"\b(?:ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|sk-proj-[A-Za-z0-9_-]{30,}|xox[bpars]-[A-Za-z0-9-]{20,})"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\b"),
    "home_path": re.compile(r"(?<![A-Za-z0-9_.:-])/(?:Users|home)/([^/\s\"'`]+)"),
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone": re.compile(r"(?<![A-Za-z0-9])(?:\+972[ -]?5|05)\d[ -]?\d{3}[ -]?\d{4}(?![A-Za-z0-9])"),
    "credential_literal": re.compile(
        r"(?i)(?:access[_-]?token|refresh[_-]?token|api[_-]?key|password)\s*[\"']?\s*[:=]\s*[\"']([^\"'\n]{16,})[\"']"),
}
SAFE_EMAILS = {"support@fizikal.co.il", "sales@fizikal.co.il",
               "noreply@github.com",
               "29139614+renovate[bot]@users.noreply.github.com"}
SAFE_FIELD_LABELS = {"Companion API key"}
PUBLIC_COMMIT_IDENTITIES = {
    "Fizikal Companion contributors <maintainers@example.invalid>",
    # Verified GitHub App identity; a public service address, not a member's email.
    "renovate[bot] <29139614+renovate[bot]@users.noreply.github.com>",
    "GitHub <noreply@github.com>",
}


def runtime_path(relative: str) -> bool:
    path = Path(relative)
    if any(part in {".local", ".venv", "runtime", "data", "backups", "__pycache__"} for part in path.parts):
        return True
    name = path.name
    if name == ".env.example":
        return False
    return any(fnmatch.fnmatch(name, pattern) for pattern in (
        ".env", ".env.*", "credentials*.json", "settings.json", "demo-state.json",
        "connections.json", "google-calendar.json", "*.db", "*.db-*", "*.sqlite*",
        "*.key", "*.age", "*.agekey", "*.har", "*.pcap", "*.pcapng", "*.ipa", "*.apk"))


def reviewed_binary(root: Path, relative: str, content: bytes) -> bool:
    """Only exact, individually reviewed brand assets may pass binary review."""
    manifest = root / "research/reviewed-brand-assets.json"
    if not manifest.exists():
        return False
    entries = json.loads(manifest.read_text()).get("assets", {})
    return entries.get(relative) == hashlib.sha256(content).hexdigest()


def scan_text(text: str, location: str) -> list[dict]:
    findings = []
    for rule, pattern in RULES.items():
        for match in pattern.finditer(text):
            value = match.group(1) if match.lastindex else match.group()
            if rule == "credential_literal" and value in SAFE_FIELD_LABELS:
                continue
            if rule == "home_path" and value in ("USER", "USERNAME", "example", "<user>"):
                continue
            if rule == "email" and (value in SAFE_EMAILS or value.endswith(
                ("@example.com", "@example.invalid", "@companion.invalid", ".test", ".example"))
                or value in ("icon@2x.png", "logo@2x.png")):
                continue
            if rule == "credential_literal" and any(
                marker in value.lower() for marker in ("synthetic", "test-token", "example", "must-not-be-accepted")
            ):
                continue
            findings.append({"rule": rule, "location": location,
                             "line": text.count("\n", 0, match.start()) + 1})
    return findings


def git(root: Path, *arguments: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *arguments])


def audit(root: Path, *, history: bool = True) -> dict:
    paths = set(git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0")) - {""}
    findings, binary_files, checked = [], [], 0
    for relative in sorted(paths):
        path = root / relative
        if not path.is_file():
            continue
        if runtime_path(relative):
            findings.append({"rule": "runtime_file_not_publishable", "location": relative})
        content = path.read_bytes()
        if b"\0" in content:
            if not reviewed_binary(root, relative, content):
                binary_files.append(relative)
            continue
        checked += 1
        findings.extend(scan_text(content.decode("utf-8", errors="replace"), relative))
    history_findings, blobs = [], 0
    if history:
        for line in git(root, "rev-list", "--objects", "--all").decode().splitlines():
            oid, _, path = line.partition(" ")
            if git(root, "cat-file", "-t", oid).strip() != b"blob":
                continue
            if runtime_path(path):
                history_findings.append({"rule": "runtime_file_in_history", "location": f"{oid}:{path}"})
            content = git(root, "cat-file", "blob", oid)
            if b"\0" not in content:
                blobs += 1
                history_findings.extend(scan_text(content.decode("utf-8", errors="replace"), f"{oid}:{path}"))
        identities = set(git(root, "log", "--all", "--format=%an <%ae>%n%cn <%ce>").decode().splitlines())
        personal = [identity for identity in identities if identity not in PUBLIC_COMMIT_IDENTITIES]
        if personal:
            history_findings.append({"rule": "author_metadata_requires_review", "location": "git-history",
                                     "identity_count": len(personal)})
    return {
        "schema_version": 1, "worktree_files_checked": checked,
        "history_blobs_checked": blobs, "history_included": history,
        "findings": findings, "history_findings": history_findings,
        "binary_files_require_review": binary_files,
        "passed": not (findings or history_findings or binary_files),
        "exclusions": "git-ignored runtime state, captures, local evidence, environments and databases",
        "limitations": ["Pattern matching cannot prove the absence of arbitrary PII or unknown secret formats.",
                        "Public vendor role addresses and reserved example identities are explicitly allowed.",
                        "Publication must contain only reviewed versioned files, never the whole work directory."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--no-history", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.root.resolve(), history=not args.no_history)
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized)
        print(f"passed={result['passed']} files={result['worktree_files_checked']} "
              f"findings={len(result['findings'])} history_findings={len(result['history_findings'])}")
    else:
        print(serialized, end="")
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
