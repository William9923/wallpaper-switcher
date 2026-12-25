#!/usr/bin/env python3
"""Cached GitHub catalog and progress-reporting image fetcher for wallpick."""

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from urllib.request import Request, urlopen

REPO = "dharmx/walls"
API = f"https://api.github.com/repos/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
INDEX_TTL = 12 * 60 * 60
CHUNK_SIZE = 128 * 1024


def cache_dir():
    root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return root / "wallpick" / "walls"


def request_json(url):
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "wallpick/0.1",
        },
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def valid_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) is not None


def valid_path(value):
    if not isinstance(value, str) or not value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and ".." not in path.parts


def parse_tree(commit, tree):
    if not valid_sha(commit):
        raise ValueError("GitHub returned an invalid commit id")
    if tree.get("truncated"):
        raise ValueError("GitHub truncated the wallpaper index; retry later")

    records = []
    for item in tree.get("tree", []):
        path = item.get("path")
        if not valid_path(path):
            continue
        pure = PurePosixPath(path)
        size = item.get("size")
        blob = item.get("sha")
        if (
            item.get("type") != "blob"
            or pure.suffix.lower() not in IMAGE_EXTENSIONS
            or len(pure.parts) < 2
            or not isinstance(size, int)
            or size <= 0
            or not valid_sha(blob)
        ):
            continue
        records.append({"path": path, "commit": commit, "blob": blob, "size": size})
    return sorted(records, key=lambda row: row["path"].casefold())


def read_cached_index(path):
    try:
        data = json.loads(path.read_text())
        if data.get("schema") == 1 and isinstance(data.get("records"), list):
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return None


def write_json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as out:
            temp_path = Path(out.name)
            json.dump(data, out, separators=(",", ":"))
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def load_index():
    path = cache_dir() / "index.json"
    cached = read_cached_index(path)
    if cached and time.time() - path.stat().st_mtime < INDEX_TTL:
        return cached["records"]

    try:
        branch = request_json(f"{API}/branches/main")
        commit = branch["commit"]["sha"]
        tree_sha = branch["commit"]["commit"]["tree"]["sha"]
        tree = request_json(f"{API}/git/trees/{tree_sha}?recursive=1")
        records = parse_tree(commit, tree)
        if not records:
            raise ValueError("GitHub returned no supported wallpaper images")
        write_json_atomic(path, {"schema": 1, "records": records})
        return records
    except Exception as error:
        if cached:
            print(f"Using cached wallpaper index; refresh failed: {error}", file=sys.stderr)
            return cached["records"]
        raise RuntimeError(f"Could not load {REPO}: {error}") from error


def validate_record(path, commit, blob, size):
    pure = PurePosixPath(path)
    if (
        not valid_path(path)
        or pure.suffix.lower() not in IMAGE_EXTENSIONS
        or not valid_sha(commit)
        or not valid_sha(blob)
        or size <= 0
    ):
        raise ValueError("Invalid remote wallpaper metadata")
    return pure.suffix.lower()


def cache_path(blob, extension):
    return cache_dir() / f"{blob}{extension}"


def format_size(size):
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}"
        value /= 1024


def draw_progress(path, received, total, pane, complete=False):
    percent = min(100 if complete else 99, received * 100 // total) if total else 0
    width = 24
    filled = percent * width // 100
    bar = "#" * filled + "-" * (width - filled)
    if pane:
        output = sys.stdout
        output.write("\x1b[2J\x1b[H")
        print(f"Downloading preview: {path}", file=output)
        print(f"{format_size(received)} / {format_size(total)}", file=output)
        print(f"[{bar}] {percent:3d}%", file=output, flush=True)
    else:
        output = sys.stderr
        output.write(
            f"\rDownloading {path}: {format_size(received)} / "
            f"{format_size(total)} [{bar}] {percent:3d}%"
        )
        if complete:
            output.write("\n")
        output.flush()


def ensure_download(path, commit, blob, size, pane):
    extension = validate_record(path, commit, blob, size)
    destination = cache_path(blob, extension)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and destination.stat().st_size == size:
        return destination
    destination.unlink(missing_ok=True)

    url = f"{RAW}/{commit}/{quote(path, safe='/')}"
    request = Request(url, headers={"User-Agent": "wallpick/0.1"})
    temp_path = None
    previous_handler = None

    def cancel(signum, frame):
        raise KeyboardInterrupt

    if threading.current_thread() is threading.main_thread():
        previous_handler = signal.signal(signal.SIGTERM, cancel)
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".wallpick-", delete=False) as out:
            temp_path = Path(out.name)
            digest = hashlib.sha1(f"blob {size}\0".encode())
            received = 0
            last_update = 0.0
            with urlopen(request, timeout=20) as response:
                while True:
                    chunk = response.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
                    now = time.monotonic()
                    if now - last_update >= 0.12:
                        draw_progress(path, received, size, pane)
                        last_update = now
                out.flush()
                os.fsync(out.fileno())

        if received != size or digest.hexdigest() != blob:
            raise ValueError("Downloaded image did not match GitHub's size/hash")
        os.replace(temp_path, destination)
        temp_path = None
        draw_progress(path, size, size, pane, complete=True)
        return destination
    finally:
        if previous_handler is not None:
            signal.signal(signal.SIGTERM, previous_handler)
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def preview(path, commit, blob, size):
    try:
        image = ensure_download(path, commit, blob, size, pane=True)
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        print(f"\x1b[2J\x1b[HPreview download failed:\n{error}", flush=True)
        return 1

    columns = max(1, int(os.environ.get("FZF_PREVIEW_COLUMNS", "40")))
    lines = max(1, int(os.environ.get("FZF_PREVIEW_LINES", "20")))
    sys.stdout.write("\x1b[2J\x1b[H")
    sys.stdout.flush()
    return subprocess.run(["chafa", f"--size={columns}x{lines}", "--", str(image)]).returncode


def main(argv):
    if argv == ["index"]:
        for row in load_index():
            print(f"{row['path']}\t{row['commit']}\t{row['blob']}\t{row['size']}")
        return 0
    if len(argv) == 5 and argv[0] in {"preview", "fetch"}:
        mode, path, commit, blob, raw_size = argv
        try:
            size = int(raw_size)
            if mode == "preview":
                return preview(path, commit, blob, size)
            image = ensure_download(path, commit, blob, size, pane=False)
            print(image)
            return 0
        except KeyboardInterrupt:
            sys.stderr.write("\nDownload cancelled.\n")
            return 130
        except Exception as error:
            print(f"wallpick: {error}", file=sys.stderr)
            return 1
    print("Usage: wallpaper-remote.py index | preview|fetch PATH COMMIT BLOB SIZE", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
