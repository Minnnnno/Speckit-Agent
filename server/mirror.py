"""Keeps the app's files safe when it runs in a container that stops when idle (Azure Container Apps scaled to zero).

The app works on the container's own disk, which is fast and allows what npm needs (symbolic links). That disk is lost
when the container stops, so this copies the files to a mounted Azure Files share every minute and when the container
is asked to stop, and copies them back when it starts. Installed packages and build output are left out: they can be
made again. Set INTAKE_MIRROR to the share's folder to turn it on. Without it, nothing happens.
"""
from __future__ import annotations

import os
import shutil
import signal
import sys
import threading
import time
from pathlib import Path

SKIP = {"node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".next", ".cache", "devops-repo"}
EVERY = 60
_lock = threading.Lock()


def _files(root: Path) -> dict[str, os.stat_result]:
    out: dict[str, os.stat_result] = {}
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP and not Path(folder, d).is_symlink()]
        for f in files:
            p = Path(folder, f)
            if p.is_symlink() or f.endswith(".tmp"):
                continue
            try:
                out[p.relative_to(root).as_posix()] = p.stat()
            except OSError:
                pass  # removed while we looked
    return out


def copy_changed(src: Path, dst: Path, delete: bool) -> int:
    """Copy what is new or changed. With delete, also remove from dst what src no longer has."""
    have, want = _files(dst) if dst.exists() else {}, _files(src)
    n = 0
    for rel, st in want.items():
        old = have.get(rel)
        if old and old.st_size == st.st_size and int(old.st_mtime) >= int(st.st_mtime):
            continue
        target = dst / rel
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, target)
            n += 1
        except OSError as e:
            sys.stderr.write(f"mirror: could not copy {rel}: {e}\n")
    if delete:
        for rel in set(have) - set(want):
            try:
                (dst / rel).unlink()
            except OSError:
                pass
    return n


def sync(home: Path, share: Path):
    with _lock:
        copy_changed(home, share, delete=True)


def share() -> Path | None:
    return Path(os.environ["INTAKE_MIRROR"]) if os.environ.get("INTAKE_MIRROR") else None


def restore(home: Path):
    """Before anything reads the files. Only the first time in a container: the disk is empty then."""
    s = share()
    if not s:
        return
    s.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    n = copy_changed(s, home, delete=False)
    print(f"Restored {n} files from {s} in {time.time() - t0:.0f} s", flush=True)


def start(home: Path) -> Path | None:
    """Keep the share up to date. Returns the share, or None when mirroring is off."""
    s = share()
    if not s:
        return None

    def loop():
        while True:
            time.sleep(EVERY)
            try:
                sync(home, s)
            except Exception as e:  # noqa: BLE001 - keep trying; the next minute may work
                sys.stderr.write(f"mirror: {e}\n")

    threading.Thread(target=loop, daemon=True).start()

    def stop(signum, frame):  # Container Apps sends SIGTERM before it stops the container
        print("Stopping: saving files", flush=True)
        try:
            sync(home, s)
        finally:
            os._exit(0)

    signal.signal(signal.SIGTERM, stop)
    return s
