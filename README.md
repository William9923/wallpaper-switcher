# wallpick

A small fzf wallpaper picker. Sources are Python modules in `sources/`; `local` and `walls` are the current providers.

## Requirements

- Bash and Python 3
- `fzf`
- `chafa`
- KDE Plasma's `plasma-apply-wallpaperimage`
- Internet access for remote sources

## Install and use

```sh
./setup.sh
wallpick                 # local library at ~/Pictures/Wallpapers
wallpick /path/to/folder # another local library
wallpick walls            # dharmx/walls
```

Type to search. **Enter** applies the highlighted wallpaper; **Esc** exits without changing it. Supported still-image formats: JPG, JPEG, PNG, WebP. This version sets the desktop wallpaper only, not the lock or login screen.

## Remote preview and downloads

For `walls`, the index contains metadata only and is cached for 12 hours (GitHub's unauthenticated API rate limit applies on refresh). On the first preview, wallpick requests a **640×360 WebP thumbnail** from [wsrv.nl](https://wsrv.nl/) and caches that small file. The full GitHub image is **not downloaded until you press Enter**. The full image is then verified against GitHub's blob hash and cached locally. Reopening cached previews is immediate.

The preview pane shows a progress bar for an uncached thumbnail. Even a fast request keeps the completed bar visible for 0.8 seconds; cached previews skip it. The full-image download shows progress in the terminal after you select it.

**Privacy/tradeoff:** thumbnail resizing uses wsrv.nl, a third-party service. It receives the public GitHub image URL and request metadata; its FAQ says request logs are kept for seven days. If you prefer not to use it, a source can provide its own thumbnail URL instead. Alacritty cannot display native terminal pixels, so Chafa falls back to colored text-art there; terminals with a supported graphics protocol can show raster previews.

Remote wallpapers are fetched from [dharmx/walls](https://github.com/dharmx/walls). Its maintainer says the images belong to their respective artists and suggests linking the repository for credit; the collection has no blanket license. Rights remain with each artist, so this tool does not grant permission to reuse or redistribute any image. Images are not bundled with wallpick.

## Add a source

Add `sources/<name>.py` with a `list_items(args)` function returning records like:

```python
{
    "label": "category/image.jpg",
    "preview": {"kind": "url", "url": "https://.../small.webp", "extension": ".webp"},
    "full": {
        "kind": "url", "url": "https://.../image.jpg", "extension": ".jpg",
        "size": 123456, "cache_key": "stable-id", "sha1": "<git-blob-sha1>",
    },
}
```

Assets may instead use `{"kind": "file", "path": "/absolute/path/image.jpg"}`. Preview and full assets are separate, so a provider can supply a small thumbnail and the original. No central source registry needs editing; the new module is available as `wallpick <name>`.

## Verify

```sh
bash -n wallpaper-picker setup.sh
./tests/smoke.sh
```

The automated tests use fake fzf/Plasma commands and do not change the desktop wallpaper. For a live check, run `wallpick walls`, wait for the uncached thumbnail progress/preview, then press Esc. Press Enter only on a wallpaper you want to apply.
