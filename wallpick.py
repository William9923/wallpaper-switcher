#!/usr/bin/env python3
"""fzf-driven picker with discoverable source providers in ./sources."""

import base64
import hashlib
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "sources"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
CHUNK_SIZE = 64 * 1024
PREVIEW_FEEDBACK_SECONDS = 0.8


def cache_root():
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "wallpick" / "assets"


def source_names():
    return sorted(path.stem for path in SOURCES.glob("*.py") if not path.name.startswith("_"))


def load_source(name):
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
        raise ValueError(f"Invalid source name: {name}")
    path = SOURCES / f"{name}.py"
    if not path.is_file():
        raise ValueError(f"Unknown source '{name}'. Available sources: {', '.join(source_names())}")
    spec = importlib.util.spec_from_file_location(f"wallpick_source_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "list_items", None)):
        raise ValueError(f"Source {name} has no list_items(args) function")
    return module


def validate_asset(asset):
    if not isinstance(asset, dict):
        raise ValueError("Source returned an invalid image asset")
    kind = asset.get("kind")
    extension = asset.get("extension", "").lower()
    if kind == "file":
        path = Path(asset.get("path", ""))
        if not path.is_file():
            raise ValueError(f"Image file no longer exists: {path}")
        return asset
    if kind != "url" or extension not in IMAGE_EXTENSIONS:
        raise ValueError("Source asset must be a local image or an HTTPS image URL")
    parsed = urlparse(asset.get("url", ""))
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Remote image URLs must use HTTPS")
    asset["extension"] = extension
    size = asset.get("size")
    if size is not None and (not isinstance(size, int) or size <= 0):
        raise ValueError("Source returned an invalid image size")
    digest = asset.get("sha1")
    if digest is not None and (size is None or re.fullmatch(r"[0-9a-f]{40}", digest) is None):
        raise ValueError("Source returned invalid hash metadata")
    return asset


def validate_item(item):
    if not isinstance(item, dict) or not isinstance(item.get("label"), str):
        raise ValueError("Source returned an invalid wallpaper entry")
    label = item["label"]
    if not label or any(ord(char) < 32 or ord(char) == 127 for char in label):
        raise ValueError("Source labels must be printable single-line text")
    item["preview"] = validate_asset(item.get("preview"))
    item["full"] = validate_asset(item.get("full"))
    return item


def pack_item(item):
    payload = base64.urlsafe_b64encode(json.dumps(item, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{item['label']}\t{payload}"


def unpack_item(payload):
    try:
        data = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        return validate_item(json.loads(data))
    except (ValueError, TypeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid wallpaper selection") from error


def format_size(size):
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}"
        value /= 1024


def draw_progress(label, received, total, pane, phase, complete=False):
    percent = min(100 if complete else 99, received * 100 // total) if total else None
    width = 24
    filled = percent * width // 100 if percent is not None else (received // CHUNK_SIZE) % width
    bar = "#" * filled + ("-" if percent is not None else ".") * (width - filled)
    if pane:
        output = sys.stdout
        output.write("\x1b[2J\x1b[H")
        print(f"{phase}: {label}", file=output)
        size_text = f"{format_size(received)} / {format_size(total)}" if total else f"{format_size(received)} received"
        print(size_text, file=output)
        suffix = f"{percent:3d}%" if percent is not None else "working"
        print(f"[{bar}] {suffix}", file=output, flush=True)
    else:
        output = sys.stderr
        size_text = f"{format_size(received)} / {format_size(total)}" if total else f"{format_size(received)} received"
        suffix = f"{percent:3d}%" if percent is not None else "working"
        output.write(f"\r{phase}: {label} · {size_text} [{bar}] {suffix}")
        if complete:
            output.write("\n")
        output.flush()


def asset_cache_path(asset):
    url = asset["url"]
    key = str(asset.get("cache_key") or url)
    key = hashlib.sha256(key.encode()).hexdigest()
    return cache_root() / f"{key}{asset['extension']}"


def download_asset(asset, label, pane):
    validate_asset(asset)
    if asset["kind"] == "file":
        return Path(asset["path"]), False

    destination = asset_cache_path(asset)
    destination.parent.mkdir(parents=True, exist_ok=True)
    expected_size = asset.get("size")
    if destination.is_file() and (expected_size is None or destination.stat().st_size == expected_size):
        return destination, False
    destination.unlink(missing_ok=True)

    pane_started = time.monotonic()
    if pane:
        draw_progress(label, 0, expected_size, pane=True, phase="Connecting")
    request = Request(asset["url"], headers={"User-Agent": "wallpick/0.1"})
    max_bytes = asset.get("max_bytes", 5 * 1024 * 1024) if pane else None
    temp_path = None
    previous_handler = None

    def cancel(signum, frame):
        raise KeyboardInterrupt

    if threading.current_thread() is threading.main_thread():
        previous_handler = signal.signal(signal.SIGTERM, cancel)
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".wallpick-", delete=False) as out:
            temp_path = Path(out.name)
            digest = hashlib.sha1(f"blob {expected_size}\0".encode()) if asset.get("sha1") else None
            received = 0
            last_update = 0.0
            with urlopen(request, timeout=25) as response:
                content_length = response.headers.get("Content-Length")
                total = expected_size or (int(content_length) if content_length and content_length.isdigit() else None)
                mime = asset.get("mime")
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
                if mime and content_type != mime:
                    raise ValueError(f"Preview service returned {content_type or 'unknown content'}, expected {mime}")
                if max_bytes and total and total > max_bytes:
                    raise ValueError(f"Preview image exceeds the {format_size(max_bytes)} limit")
                if pane:
                    draw_progress(label, 0, total, pane=True, phase="Downloading preview")
                while True:
                    chunk = response.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    received += len(chunk)
                    if max_bytes and received > max_bytes:
                        raise ValueError(f"Preview image exceeds the {format_size(max_bytes)} limit")
                    out.write(chunk)
                    if digest:
                        digest.update(chunk)
                    now = time.monotonic()
                    if now - last_update >= 0.12:
                        draw_progress(label, received, total, pane, "Downloading preview" if pane else "Downloading original")
                        last_update = now
                out.flush()
                os.fsync(out.fileno())

        if expected_size is not None and received != expected_size:
            raise ValueError("Downloaded image did not match the catalog size")
        if digest and digest.hexdigest() != asset["sha1"]:
            raise ValueError("Downloaded image did not match GitHub's blob hash")
        os.replace(temp_path, destination)
        temp_path = None
        if pane:
            draw_progress(label, received, total, pane=True, phase="Preview ready", complete=True)
            delay = PREVIEW_FEEDBACK_SECONDS - (time.monotonic() - pane_started)
            if delay > 0:
                time.sleep(delay)
        else:
            draw_progress(label, received, total, pane=False, phase="Downloaded original", complete=True)
        return destination, True
    finally:
        if previous_handler is not None:
            signal.signal(signal.SIGTERM, previous_handler)
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def render_preview(item):
    try:
        image, _ = download_asset(item["preview"], item["label"], pane=True)
        columns = max(1, int(os.environ.get("FZF_PREVIEW_COLUMNS", "40")))
        lines = max(1, int(os.environ.get("FZF_PREVIEW_LINES", "20")))
        sys.stdout.write("\x1b[2J\x1b[H")
        sys.stdout.flush()
        return subprocess.run(["chafa", f"--size={columns}x{lines}", "--", str(image)]).returncode
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        print(f"\x1b[2J\x1b[HPreview unavailable:\n{error}", flush=True)
        return 1


def run_picker(source_name, source_args):
    source = load_source(source_name)
    items = [validate_item(item) for item in source.list_items(source_args)]
    if not items:
        raise ValueError(f"No wallpapers found in source '{source_name}'")
    records = "\n".join(pack_item(item) for item in items) + "\n"
    env = os.environ.copy()
    env["WALLPICK_ROOT"] = str(ROOT)
    preview_command = 'python3 "$WALLPICK_ROOT/wallpick.py" preview {2}'
    command = [
        "fzf",
        "--delimiter=\t",
        "--with-nth=1",
        f"--prompt={source_name}> ",
        "--preview-window=right,60%,border-left",
        f"--preview={preview_command}",
    ]
    result = subprocess.run(command, input=records, text=True, stdout=subprocess.PIPE, env=env)
    if result.returncode in (1, 130):
        return 0
    if result.returncode != 0:
        return result.returncode
    selected = result.stdout.rstrip("\n")
    if not selected:
        return 0
    fields = selected.split("\t", 1)
    if len(fields) != 2:
        raise ValueError("fzf returned an invalid selection")
    item = unpack_item(fields[1])
    image, _ = download_asset(item["full"], item["label"], pane=False)
    apply = subprocess.run(["plasma-apply-wallpaperimage", str(image)])
    return apply.returncode


def usage():
    print("Usage: wallpick [SOURCE [SOURCE_ARGS...]]")
    print("       wallpick local [WALLPAPER_DIRECTORY]")
    print("       wallpick walls")
    print("Sources: " + ", ".join(source_names()))


def main(argv):
    if argv and argv[0] == "preview" and len(argv) == 2:
        try:
            return render_preview(unpack_item(argv[1]))
        except Exception as error:
            print(f"wallpick: {error}", file=sys.stderr)
            return 1
    if argv in ([], ["--help"], ["-h"]):
        usage()
        return 0

    if argv[0] == "local":
        source_name, source_args = "local", argv[1:]
    elif Path(argv[0]).is_dir():
        source_name, source_args = "local", argv
    else:
        source_name, source_args = argv[0], argv[1:]

    try:
        return run_picker(source_name, source_args)
    except Exception as error:
        print(f"wallpick: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
