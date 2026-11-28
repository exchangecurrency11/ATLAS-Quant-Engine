#!/usr/bin/env python3
"""Publish a structure snapshot only against the main commit used to build it."""

from concurrent.futures import Future
import errno
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import tempfile
from threading import Thread
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from market_structure import unique_json_object

MAIN = "refs/heads/main"
INPUT = "market_data.json"
BUILDER = "build_market_structure.py"
PINNED_PATHS = (INPUT, BUILDER, "market_structure.py", "scripts/market_structure_publish.py")
OUTPUT = "market_structure_data.json"
SECONDS = {"1hour": 3600, "4hour": 14400, "daily": 86400}
HISTORY_URL = "https://btc-sol-futures-test.exchange-currency-1111.workers.dev/history"
HISTORY_MAX_BYTES = 8 * 1024 * 1024
HISTORY_TIMEOUT = 60
HISTORY_TOTAL_TIMEOUT = 300
HISTORY_RETRY_DELAY = 3
TRANSIENT_HTTP = {408, 429, 500, 502, 503, 504, 522, 524}
TRANSIENT_ERRNOS = {errno.ECONNRESET, errno.ECONNABORTED, errno.ETIMEDOUT,
                    errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH,
                    socket.EAI_AGAIN}
PAIRS = {
    (symbol, interval)
    for symbol in ("BTCUSDT_PERP.A", "SOLUSDT_PERP.A")
    for interval in SECONDS
}


def git(*args, data=None, env=None):
    return subprocess.run(
        ["git", *args],
        input=data,
        stdout=subprocess.PIPE,
        env={**os.environ, **(env or {}), "GIT_TERMINAL_PROMPT": "0"},
        check=True,
    ).stdout


def oid(*args, **kwargs):
    return git(*args, **kwargs).decode("ascii").strip()


def blob(commit, path):
    return oid("rev-parse", "--verify", f"{commit}:{path}")


def pin(commit):
    blobs = {path: blob(commit, path) for path in PINNED_PATHS}
    for path, object_id in blobs.items():
        if oid("cat-file", "-t", object_id) != "blob":
            raise ValueError(f"Expected a Git blob for {path}")
    return blobs


def verify_worktree(blobs):
    for path, expected in blobs.items():
        if Path(path).is_symlink() or oid("hash-object", "--no-filters", "--", path) != expected:
            raise ValueError(f"Working copy differs from pinned blob for {path}")


def history_digests():
    return {
        path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
        for path in (f"history_{interval}.json" for interval in SECONDS)
    }


def read_history_response(url, timeout):
    with urlopen(url, timeout=timeout) as response:
        length = getattr(response, "length", None)
        if length is not None and length > HISTORY_MAX_BYTES:
            raise ValueError("History response exceeds size limit")
        content = response.read(HISTORY_MAX_BYTES + 1)
        if len(content) > HISTORY_MAX_BYTES:
            raise ValueError("History response exceeds size limit")
        if length is not None and len(content) != length:
            raise IncompleteRead(content, length - len(content))
        return content


def download_attempt(url, timeout):
    # urllib's socket timeout is per operation. Bound the caller's wait across
    # DNS, headers and body. The daemon request can outlive that wait and
    # never writes to disk.
    result = Future()

    def read():
        try:
            result.set_result(read_history_response(url, timeout))
        except Exception as exc:
            result.set_exception(exc)

    Thread(target=read, daemon=True).start()
    return result.result(timeout=timeout)


def transient_download_error(error):
    if isinstance(error, HTTPError):
        error.close()
        return error.code in TRANSIENT_HTTP
    if isinstance(error, URLError):
        error = error.reason
    return (isinstance(error, (TimeoutError, IncompleteRead, ConnectionResetError,
                               ConnectionAbortedError))
            or isinstance(error, OSError) and error.errno in TRANSIENT_ERRNOS)


def remaining_history_budget(deadline, required=0):
    remaining = deadline - time.monotonic()
    if remaining <= required:
        raise TimeoutError("Aggregate history download deadline exhausted (300 seconds)")
    return remaining


def download_history():
    deadline = time.monotonic() + HISTORY_TOTAL_TIMEOUT
    downloads = {}
    for interval in SECONDS:
        for attempt in range(3):
            timeout = min(HISTORY_TIMEOUT, remaining_history_budget(deadline))
            try:
                downloads[f"history_{interval}.json"] = download_attempt(
                    f"{HISTORY_URL}?interval={interval}", timeout
                )
                break
            except (OSError, IncompleteRead, ValueError) as exc:
                transient = transient_download_error(exc)
                remaining_history_budget(deadline)
                if not transient:
                    raise
                if attempt == 2:
                    raise OSError(f"History download failed for {interval}: {exc}") from exc
                remaining_history_budget(deadline, HISTORY_RETRY_DELAY)
                time.sleep(HISTORY_RETRY_DELAY)

    digests = {}
    for path, content in downloads.items():
        remaining_history_budget(deadline)
        Path(path).write_bytes(content)
        digests[path] = hashlib.sha256(content).hexdigest()
    return digests


def verify_remote(base):
    advertised = git("ls-remote", "--exit-code", "origin", MAIN).split()
    if advertised != [base.encode(), MAIN.encode()]:
        raise ValueError("Remote main changed since the build base")


def verify_inputs(base, blobs, history=None):
    if oid("rev-parse", "--verify", "HEAD^{commit}") != base:
        raise ValueError("HEAD changed since the build base")
    verify_worktree(blobs)
    if history is not None:
        for path, digest in history_digests().items():
            if history.get(path) != digest:
                raise ValueError(f"History input changed since download: {path}")


def ready_closes(content, path, field):
    try:
        document = json.loads(content, object_pairs_hook=unique_json_object)
        if path == INPUT and document["ok"] is not True:
            raise ValueError("snapshot is unsuccessful")
        closes = {}
        for row in document["results"]:
            pair = (row["symbol"], row["interval"])
            if pair not in PAIRS or pair in closes or row["status"] != "READY":
                raise ValueError("unexpected, duplicate or non-READY group")
            close = datetime.fromisoformat(row[field].replace("Z", "+00:00"))
            if close.utcoffset() != timezone.utc.utcoffset(None):
                raise ValueError("closure must use UTC")
            closes[pair] = close.timestamp()
        if closes.keys() != PAIRS:
            raise ValueError("expected all six READY groups")
        return closes
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"Invalid {path}: {exc}") from exc


def verify_closures(input_bytes, output_bytes, now):
    market = ready_closes(input_bytes, INPUT, "closeTimeUTC")
    structure = ready_closes(output_bytes, OUTPUT, "lastCloseTimeUTC")
    for pair, close in market.items():
        seconds = SECONDS[pair[1]]
        if close != now // seconds * seconds or structure[pair] != close:
            raise ValueError(f"Stale or mismatched UTC closure for {' '.join(pair)}")


def make_candidate(base, output_bytes, index):
    env = {"GIT_INDEX_FILE": str(index)}
    output_blob = oid("hash-object", "-w", "--stdin", data=output_bytes)
    entry = git("ls-tree", base, "--", OUTPUT).split()
    if entry and entry[1:3] == [b"blob", output_blob.encode()]:
        return None
    git("read-tree", base, env=env)
    git("update-index", "--add", "--cacheinfo", f"100644,{output_blob},{OUTPUT}", env=env)
    tree = oid("write-tree", env=env)
    identity = {
        "GIT_AUTHOR_NAME": "github-actions[bot]",
        "GIT_AUTHOR_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
        "GIT_COMMITTER_NAME": "github-actions[bot]",
        "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
    }
    candidate = oid(
        "commit-tree", tree, "-p", base, "--no-gpg-sign",
        "-m", "Update BTC SOL market structure data", env=identity,
    )
    parents = git("rev-list", "--parents", "-n", "1", candidate).split()
    paths = git("diff-tree", "--no-commit-id", "--name-only", "--no-renames",
                "-r", "-z", base, candidate)
    if parents != [candidate.encode(), base.encode()] or paths != OUTPUT.encode() + b"\0":
        raise ValueError("Candidate must be a direct child changing only the structure snapshot")
    return candidate


def run_builder():
    subprocess.run([sys.executable, "-B", BUILDER], check=True)


def pre_push(base, candidate, updates, clock=time.time, *, history=None):
    lines = updates.splitlines()
    if len(lines) != 1:
        raise ValueError("Expected exactly one pre-push ref update")
    fields = lines[0].split()
    if len(fields) != 4 or fields[1:3] != [candidate, MAIN]:
        raise ValueError("Unexpected pre-push candidate or destination")
    if fields[3] != base:
        raise ValueError("Remote main changed since the build base")
    if history is not None:
        verify_inputs(base, pin(base), history)
    verify_closures(git("cat-file", "blob", f"{base}:{INPUT}"),
                    git("cat-file", "blob", f"{candidate}:{OUTPUT}"), clock())


def publish(clock=time.time):
    base = oid("rev-parse", "--verify", "HEAD^{commit}")
    blobs = pin(base)
    verify_remote(base)
    verify_inputs(base, blobs)
    input_bytes = git("cat-file", "blob", blobs[INPUT])
    history = download_history()
    verify_remote(base)
    verify_inputs(base, blobs, history)
    run_builder()
    verify_inputs(base, blobs, history)
    output_bytes = Path(OUTPUT).read_bytes()
    verify_closures(input_bytes, output_bytes, clock())

    with tempfile.TemporaryDirectory(prefix="market-structure-") as directory:
        temp = Path(directory)
        candidate = make_candidate(base, output_bytes, temp / "index")
        git("fetch", "--no-tags", "--no-recurse-submodules", "origin", MAIN)
        target = oid("rev-parse", "--verify", "FETCH_HEAD^{commit}")
        if pin(target) != blobs or target != base:
            raise ValueError("Remote main changed since the build base")
        verify_inputs(base, blobs, history)
        verify_closures(input_bytes, output_bytes, clock())
        if candidate is None:
            print("Market structure data unchanged")
            return

        hook = temp / "pre-push"
        command = [
            sys.executable, "-B", str(Path(__file__).resolve()), "pre-push",
            base, candidate, json.dumps(history),
        ]
        hook.write_bytes(f"#!/bin/sh\nexec {shlex.join(command)}\n".encode("utf-8"))
        hook.chmod(0o755)
        # This connection's advertised ref becomes the old OID checked by receive-pack.
        git("-c", f"core.hooksPath={temp.as_posix()}", "push", "--no-follow-tags",
            "--recurse-submodules=no", "origin", f"{candidate}:{MAIN}")


if __name__ == "__main__":
    try:
        if len(sys.argv) == 1:
            publish()
        elif len(sys.argv) == 5 and sys.argv[1] == "pre-push":
            history = json.loads(sys.argv[4], object_pairs_hook=unique_json_object)
            pre_push(sys.argv[2], sys.argv[3], sys.stdin.read(), history=history)
        else:
            raise ValueError("Invalid market structure publisher arguments")
    except subprocess.CalledProcessError as exc:
        operation = "Git push" if exc.cmd[0] == "git" and "push" in exc.cmd else "Build or Git command"
        sys.exit(f"Market structure publication stopped: {operation} failed ({exc.returncode})")
    except (OSError, ValueError) as exc:
        sys.exit(f"Market structure publication stopped: {exc}")
