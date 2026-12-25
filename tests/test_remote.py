#!/usr/bin/env python3
import hashlib
import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wallpaper_remote", ROOT / "wallpaper-remote.py")
remote = importlib.util.module_from_spec(spec)
spec.loader.exec_module(remote)


def git_blob_sha(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


class FakeResponse:
    def __init__(self, data):
        self.data = io.BytesIO(data)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, size):
        return self.data.read(size)


class RemoteTests(unittest.TestCase):
    def test_tree_filters_supported_safe_images(self):
        commit = "a" * 40
        blob = "b" * 40
        tree = {"truncated": False, "tree": [
            {"type": "blob", "path": "nature/trees.jpg", "sha": blob, "size": 12},
            {"type": "blob", "path": "animated/loop.gif", "sha": blob, "size": 12},
            {"type": "blob", "path": "../outside.jpg", "sha": blob, "size": 12},
            {"type": "blob", "path": 123, "sha": blob, "size": 12},
            {"type": "blob", "path": "nature/\x1b[2J.png", "sha": blob, "size": 12},
            {"type": "tree", "path": "nature", "sha": blob},
        ]}
        self.assertEqual([row["path"] for row in remote.parse_tree(commit, tree)], ["nature/trees.jpg"])

    def test_download_is_verified_cached_and_shows_completion(self):
        body = b"not an image, but a valid fixture body"
        blob = git_blob_sha(body)
        commit = "a" * 40
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(remote, "cache_dir", return_value=Path(temp)), \
                 patch.object(remote, "urlopen", return_value=FakeResponse(body)) as open_url, \
                 redirect_stdout(io.StringIO()) as output:
                image = remote.ensure_download("nature/test.jpg", commit, blob, len(body), pane=True)
                self.assertEqual(remote.ensure_download("nature/test.jpg", commit, blob, len(body), pane=True), image)
            self.assertEqual(image.read_bytes(), body)
            self.assertIn("100%", output.getvalue())
            open_url.assert_called_once()
            self.assertEqual(list(Path(temp).glob(".wallpick-*")), [])

    def test_bad_blob_is_never_cached_or_marked_complete(self):
        body = b"wrong content"
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(remote, "cache_dir", return_value=Path(temp)), \
                 patch.object(remote, "urlopen", return_value=FakeResponse(body)), \
                 redirect_stderr(io.StringIO()) as output:
                with self.assertRaisesRegex(ValueError, "did not match"):
                    remote.ensure_download("nature/test.jpg", "a" * 40, "b" * 40, len(body), pane=False)
            self.assertNotIn("100%", output.getvalue())
            self.assertEqual(list(Path(temp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
