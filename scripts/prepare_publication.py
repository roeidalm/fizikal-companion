#!/usr/bin/env python3
"""Create a clean local publication snapshot, with generic commit identity.

Does not create a GitHub repository or push. Preserves the original local Git
history and ignored evidence. The source worktree must be committed and clean.
"""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

from audit_publication import audit, git


def prepare(root: Path, destination: Path):
    if git(root, "status", "--porcelain").strip():
        raise RuntimeError("Commit the reviewed source before preparing publication.")
    if destination.exists():
        raise RuntimeError("Choose a new destination; an existing snapshot will not be overwritten.")
    result = audit(root, history=False)
    if not result["passed"]:
        raise RuntimeError("The current files did not pass the publication audit.")
    destination.mkdir(parents=True)
    for name in git(root, "ls-files", "-z").decode().split("\0"):
        if not name:
            continue
        source, target = root / name, destination / name
        if source.is_symlink():
            raise RuntimeError("Publication symlinks require explicit review.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
        target.chmod(source.stat().st_mode & 0o777)
    subprocess.run(["git", "init", "-b", "main", str(destination)], check=True, capture_output=True)
    git(destination, "add", ".")
    env = {**os.environ, "GIT_AUTHOR_NAME": "Fizikal Companion contributors",
           "GIT_AUTHOR_EMAIL": "maintainers@example.invalid",
           "GIT_COMMITTER_NAME": "Fizikal Companion contributors",
           "GIT_COMMITTER_EMAIL": "maintainers@example.invalid"}
    subprocess.run(["git", "-C", str(destination), "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-m",
                    "Initial reviewed Fizikal Companion demo"], env=env, check=True, capture_output=True)
    final = audit(destination)
    if not final["passed"]:
        raise RuntimeError("The publication snapshot needs further review; it has not been pushed.")
    return {"files": final["worktree_files_checked"], "history_blobs": final["history_blobs_checked"],
            "commit": git(destination, "rev-parse", "HEAD").decode().strip(), "pushed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    result = prepare(args.root.resolve(), args.destination.resolve())
    print(f"Prepared {result['files']} files; commit {result['commit']}; pushed=False")


if __name__ == "__main__":
    main()
