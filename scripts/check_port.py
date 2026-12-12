#!/usr/bin/env python3
"""Check inherited application files and endpoint coverage against pinned hashes.

This is a structural parity check. Behavioral regression and integration tests
remain required; it makes no claim that native Fizikal semantics are verified.
"""
import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_BANNER = "# Ported Arbox core: legacy DTOs, comments and fixture codes are not verified Fizikal contracts.\n"
ADAPTATIONS = {
    "fizikal-server/app/main.py": "Exclusive state lock for serving or offline migration; existing application lifespan retained",
    "fizikal-server/app/api.py": "Demo setup defaults and explicit provider status; inherited application routes retained",
    "fizikal-server/frontend/index.html": "Phone-free demo onboarding and persistent demo banner",
    "fizikal-server/frontend/app.js": "Clear journal immediately on club change, ignore stale reads, and block actions during switching; regressions added",
    "fizikal-server/frontend/release-notes.json": "Fizikal's own version history; source release history retained only as a test fixture",
    "fizikal-server/tests/test_release_notes.cjs": "Run unchanged release-history assertions against the original fixture",
    "custom_components/fizikal_companion/manifest.json": "Independent project release version",
    "fizikal-server/Dockerfile": "Root build context includes shared native contracts",
    "fizikal-server/tests/test_cancellation_flow.py": "Mock canonical cancellation decisions instead of Arbox HTTP paths and 513 interpretation",
    "fizikal-server/tests/google_calendar.cjs": "Synthetic Google project ID remains valid after branding",
    "tests/ha/test_feedback.py": "Explicitly label synthetic test capability",
    "tests/ha/test_feedback_websocket.py": "Explicitly label synthetic test capability",
    "tests/ha/test_panel_api.py": "Keep expectations aligned with the explicitly synthetic capability fixture",
}


def routes(path: Path) -> list[list[str]]:
    result = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                        and decorator.func.attr in {"get", "post", "put", "delete", "patch"}
                        and decorator.args and isinstance(decorator.args[0], ast.Constant)
                        and isinstance(decorator.args[0].value, str)):
                    result.append([decorator.func.attr, decorator.args[0].value])
    return sorted(result)


def main():
    manifest = json.loads((ROOT / "research/port-manifest.json").read_text())
    failures, checked = [], 0
    for record in manifest["files"]:
        name = record["target"]
        path = ROOT / name
        if not path.exists():
            failures.append(name + ": missing")
        elif name not in ADAPTATIONS:
            content = path.read_bytes()
            if path.suffix == ".py":
                content = content.removeprefix(PYTHON_BANNER.encode())
            if hashlib.sha256(content).hexdigest() != record["ported_sha256"]:
                failures.append(name + ": unreviewed difference")
            checked += 1
    count = 0
    for name, expected in manifest["routes"].items():
        current = routes(ROOT / name)
        missing = [route for route in expected if route not in current]
        count += len(expected)
        if missing:
            failures.append(name + ": missing routes " + str(missing))
    print(json.dumps({"source_revision": manifest["source_revision"],
                      "inherited_files_checked": checked, "inherited_routes_checked": count,
                      "reviewed_adaptations": ADAPTATIONS, "failures": failures,
                      "passed": not failures}, ensure_ascii=False, indent=2))
    raise SystemExit(bool(failures))


if __name__ == "__main__":
    main()
