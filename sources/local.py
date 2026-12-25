from pathlib import Path
import os

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def list_items(args):
    if len(args) > 1:
        raise ValueError("Usage: wallpick local [WALLPAPER_DIRECTORY]")
    root = Path(args[0] if args else os.environ.get("WALLPAPER_LIBRARY", Path.home() / "Pictures/Wallpapers"))
    if not root.is_dir():
        raise ValueError(f"Wallpaper directory not found: {root}")
    root = root.resolve()
    return [
        {
            "id": str(path),
            "label": path.relative_to(root).as_posix(),
            "preview": {"kind": "file", "path": str(path)},
            "full": {"kind": "file", "path": str(path)},
        }
        for path in sorted(root.rglob("*"), key=lambda path: str(path).casefold())
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    ]
