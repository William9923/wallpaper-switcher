#!/usr/bin/env python3
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wallpick", ROOT / "wallpick.py")
wallpick = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wallpick)


def load_walls_source():
    source_spec = importlib.util.spec_from_file_location("walls_source", ROOT / "sources/walls.py")
    source = importlib.util.module_from_spec(source_spec)
    source_spec.loader.exec_module(source)
    return source


def git_blob_sha(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


class FakeResponse:
    def __init__(self, data, mime):
        self.data = io.BytesIO(data)
        self.headers = {"Content-Length": str(len(data)), "Content-Type": mime}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, size):
        return self.data.read(size)


class WallpickTests(unittest.TestCase):
    def test_sources_are_discovered_without_registry_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            Path(temp, "extra.py").write_text("def list_items(args): return []" + chr(10))
            with patch.object(wallpick, "SOURCES", Path(temp)):
                self.assertEqual(wallpick.source_names(), ["extra"])
                self.assertEqual(wallpick.load_source("extra").list_items([]), [])

    def test_walls_index_parsing_and_cache(self):
        source = load_walls_source()
        commit, tree_sha, blob = "a" * 40, "c" * 40, "b" * 40
        branch = {"commit": {"sha": commit, "commit": {"tree": {"sha": tree_sha}}}}
        tree = {"truncated": False, "tree": [
            {"type": "blob", "path": "nature/test.jpg", "sha": blob, "size": 12},
            {"type": "blob", "path": "animated/loop.gif", "sha": blob, "size": 12},
        ]}
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(source, "cache_root", return_value=Path(temp)):
                with patch.object(source, "request_json", side_effect=[branch, tree]) as request:
                    expected = (commit, [{"path": "nature/test.jpg", "size": 12, "blob": blob}])
                    self.assertEqual(source.load_index(), expected)
                    request.reset_mock(side_effect=True)
                    self.assertEqual(source.load_index()[0], commit)
                    request.assert_not_called()

    def test_previous_walls_cache_is_migrated_without_an_api_request(self):
        source = load_walls_source()
        commit, blob = "a" * 40, "b" * 40
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "wallpick"
            legacy = root / "walls" / "index.json"
            legacy.parent.mkdir(parents=True)
            legacy.write_text(json.dumps({"schema": 1, "records": [
                {"path": "nature/test.jpg", "commit": commit, "blob": blob, "size": 12},
            ]}))
            with patch.object(source, "cache_root", return_value=root / "sources/walls"), \
                 patch.object(source, "request_json") as request:
                self.assertEqual(source.load_index(), (commit, [{"path": "nature/test.jpg", "size": 12, "blob": blob}]))
                request.assert_not_called()
            self.assertTrue((root / "sources/walls/index.json").is_file())

    def test_walls_has_small_preview_and_separate_original(self):
        source = load_walls_source()
        commit = "a" * 40
        blob = "b" * 40
        rows = [{"path": "nature/test.jpg", "size": 6_000_000, "blob": blob}]
        with patch.object(source, "load_index", return_value=(commit, rows)):
            item = source.list_items([])[0]
        self.assertIn("wsrv.nl", item["preview"]["url"])
        self.assertIn("w=640", item["preview"]["url"])
        self.assertIn("output=webp", item["preview"]["url"])
        self.assertIn("raw.githubusercontent.com", item["full"]["url"])
        self.assertEqual(item["full"]["size"], 6_000_000)
        self.assertEqual(item["full"]["sha1"], blob)
        self.assertNotEqual(item["preview"]["url"], item["full"]["url"])

    def test_preview_and_original_have_distinct_verified_cache_files(self):
        thumbnail = b"small webp fixture"
        original = b"larger original fixture"
        blob = git_blob_sha(original)
        preview_asset = {
            "kind": "url", "url": "https://thumb.example.test/a.webp",
            "extension": ".webp", "mime": "image/webp", "max_bytes": 1024,
        }
        full_asset = {
            "kind": "url", "url": "https://raw.example.test/a.jpg", "extension": ".jpg",
            "size": len(original), "sha1": blob, "cache_key": blob,
        }
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(wallpick, "cache_root", return_value=Path(temp)), \
                 patch.object(wallpick, "urlopen", side_effect=[FakeResponse(thumbnail, "image/webp"), FakeResponse(original, "image/jpeg")]), \
                 patch.object(wallpick.time, "sleep") as sleep, \
                 redirect_stdout(io.StringIO()) as output, \
                 redirect_stderr(io.StringIO()) as errors:
                preview_path, _ = wallpick.download_asset(preview_asset, "nature/a.jpg", pane=True)
                self.assertFalse(wallpick.asset_cache_path(full_asset).exists())
                original_path, _ = wallpick.download_asset(full_asset, "nature/a.jpg", pane=False)
            self.assertEqual(preview_path.read_bytes(), thumbnail)
            self.assertEqual(original_path.read_bytes(), original)
            self.assertNotEqual(preview_path, original_path)
            self.assertIn("Connecting", output.getvalue())
            self.assertIn("Preview ready", output.getvalue())
            self.assertIn("100%", output.getvalue())
            self.assertIn("Downloaded original", errors.getvalue())
            sleep.assert_called_once()
            self.assertEqual(list(Path(temp).glob(".wallpick-*")), [])

    def test_wrong_original_hash_is_not_cached(self):
        body = b"wrong original"
        asset = {
            "kind": "url", "url": "https://raw.example.test/a.jpg", "extension": ".jpg",
            "size": len(body), "sha1": "b" * 40,
        }
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(wallpick, "cache_root", return_value=Path(temp)), \
                 patch.object(wallpick, "urlopen", return_value=FakeResponse(body, "image/jpeg")), \
                 redirect_stderr(io.StringIO()):
                with self.assertRaisesRegex(ValueError, "blob hash"):
                    wallpick.download_asset(asset, "nature/a.jpg", pane=False)
            self.assertEqual(list(Path(temp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
