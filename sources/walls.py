"""dharmx/walls provider. Add other providers as modules beside this file."""

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

REPO = "dharmx/walls"
API = f"https://api.github.com/repos/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
INDEX_TTL = 12 * 60 * 60


def cache_root():
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "wallpick" / "sources" / "walls"


def request_json(url):
    request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "wallpick/0.1"})
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def valid_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) is not None


def valid_record(path, size, blob):
    if not isinstance(path, str) or any(ord(char) < 32 or ord(char) == 127 for char in path):
        return False
    pure = PurePosixPath(path)
    return (
        len(pure.parts) >= 2
        and not pure.is_absolute()
        and ".." not in pure.parts
        and pure.suffix.lower() in IMAGE_EXTENSIONS
        and isinstance(size, int)
        and size > 0
        and valid_sha(blob)
    )


def list_tree(commit, tree):
    if not valid_sha(commit):
        raise ValueError("GitHub returned an invalid commit id")
    if tree.get("truncated"):
        raise ValueError("GitHub truncated the wallpaper index; retry later")
    records = []
    for item in tree.get("tree", []):
        path = item.get("path")
        size = item.get("size")
        blob = item.get("sha")
        if item.get("type") == "blob" and valid_record(path, size, blob):
            records.append({"path": path, "size": size, "blob": blob})
    return sorted(records, key=lambda row: row["path"].casefold()), commit


def load_legacy_index():
    path = cache_root().parents[1] / "walls" / "index.json"
    try:
        legacy = json.loads(path.read_text())
        commits = {row.get("commit") for row in legacy.get("records", [])}
        if legacy.get("schema") != 1 or len(commits) != 1:
            return None
        commit = commits.pop()
        if not valid_sha(commit):
            return None
        records = [
            {"path": row["path"], "size": row["size"], "blob": row["blob"]}
            for row in legacy["records"]
            if valid_record(row.get("path"), row.get("size"), row.get("blob"))
        ]
        return (commit, sorted(records, key=lambda row: row["path"].casefold())) if records else None
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None


def write_index(path, commit, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as out:
            temp_path = Path(out.name)
            json.dump({"schema": 1, "commit": commit, "records": records}, out, separators=(",", ":"))
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def load_index():
    path = cache_root() / "index.json"
    cached = None
    try:
        cached = json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    if not cached:
        migrated = load_legacy_index()
        if migrated:
            write_index(path, *migrated)
            cached = {"schema": 1, "commit": migrated[0], "records": migrated[1]}
    if cached and cached.get("schema") == 1 and time.time() - path.stat().st_mtime < INDEX_TTL:
        return cached["commit"], cached["records"]

    try:
        branch = request_json(f"{API}/branches/main")
        commit = branch["commit"]["sha"]
        tree_sha = branch["commit"]["commit"]["tree"]["sha"]
        tree = request_json(f"{API}/git/trees/{tree_sha}?recursive=1")
        records, commit = list_tree(commit, tree)
        if not records:
            raise ValueError("GitHub returned no supported wallpaper images")
        write_index(path, commit, records)
        return commit, records
    except Exception as error:
        if cached and cached.get("schema") == 1:
            print(f"Using cached walls index; refresh failed: {error}", file=sys.stderr)
            return cached["commit"], cached["records"]
        raise RuntimeError(f"Could not load {REPO}: {error}") from error


def list_items(args):
    if args:
        raise ValueError("Usage: wallpick walls")
    commit, records = load_index()
    items = []
    for row in records:
        path = row["path"]
        full_url = f"{RAW}/{commit}/{quote(path, safe='/')}"
        preview_url = "https://wsrv.nl/?" + urlencode({
            "url": full_url,
            "w": "640",
            "h": "360",
            "fit": "inside",
            "we": "1",
            "output": "webp",
            "q": "72",
        })
        items.append({
            "id": path,
            "label": path,
            "preview": {
                "kind": "url",
                "url": preview_url,
                "extension": ".webp",
                "max_bytes": 2 * 1024 * 1024,
                "mime": "image/webp",
            },
            "full": {
                "kind": "url",
                "url": full_url,
                "extension": PurePosixPath(path).suffix.lower(),
                "cache_key": row["blob"],
                "size": row["size"],
                "sha1": row["blob"],
            },
        })
    return items
