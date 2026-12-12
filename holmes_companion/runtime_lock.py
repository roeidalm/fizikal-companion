"""Exclusive ownership of Companion state during serving or offline transfer."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path

LOCK_NAME = ".companion-state.lock"


class StateInUse(RuntimeError):
    pass


@contextmanager
def exclusive_state(directory: str | Path, *, create: bool = True):
    path = Path(directory)
    if create:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.is_dir():
        raise ValueError("A Companion data directory is required")
    if (path / ".restore-incomplete").exists():
        raise ValueError("A previous restore is incomplete; review the destination before startup")
    fd = os.open(path / LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StateInUse("Companion is running or another transfer owns this data directory") from None
        yield
    finally:
        os.close(fd)
