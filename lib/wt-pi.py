"""Launch Pi in the right pane, with a unique session display name."""

import fcntl
import hashlib
import itertools
import json
import os
from pathlib import Path
import sys


def read_object(path):
    try:
        data = json.loads(path.read_bytes())
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def session_directory():
    agent = Path(os.environ.get("PI_CODING_AGENT_DIR", "~/.pi/agent")).expanduser()
    directory = os.environ.get("PI_CODING_AGENT_SESSION_DIR")
    if not directory:
        directory = (read_object(Path(".pi/settings.json")).get("sessionDir") or
                     read_object(agent / "settings.json").get("sessionDir"))
    return Path(directory).expanduser() if directory else agent / "sessions"


def used_names(cache):
    names = set()
    for path in session_directory().rglob("*.jsonl"):
        name = None
        try:
            with path.open("rb") as entries:
                for line in entries:
                    # Avoid decoding conversation history; only the last
                    # session_info entry sets the current display name.
                    if b'"session_info"' not in line:
                        continue
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue  # e.g. a partial append by a running session
                    if isinstance(entry, dict) and entry.get("type") == "session_info":
                        name = entry.get("name")
        except FileNotFoundError:
            continue
        if isinstance(name, str):
            names.add(name)

    # spi also knows about running sessions not yet flushed to disk.
    for path in (cache / "spi").glob("*.json"):
        metadata = read_object(path)
        pid, name = metadata.get("pid"), metadata.get("session_name")
        if isinstance(pid, int) and pid > 0 and isinstance(name, str):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            names.add(name)
    return names


def launch(base, executable):
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    locks = cache / "wt" / "pi-names"
    locks.mkdir(mode=0o700, parents=True, exist_ok=True)
    names = used_names(cache)
    for number in itertools.count():
        name = f"{base}_{number}" if number else base
        if name in names:
            continue
        # Two simultaneous launches can both precede Pi's first disk write.
        # Carry the reservation through exec; the kernel releases it on exit.
        key = hashlib.sha256(os.fsencode(name)).hexdigest()
        with (locks / key).open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            os.set_inheritable(lock.fileno(), True)
            os.execl(executable, "pi", "--name", name)


if __name__ == "__main__":
    launch(sys.argv[1], sys.argv[2])
