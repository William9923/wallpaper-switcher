# Wallpaper picker

A small KDE Plasma wallpaper picker. Search local wallpapers or the optional `dharmx/walls` collection with fzf, preview the selected image, and press Enter to apply it to the desktop.

## Requirements

- Bash
- `fzf`
- `chafa` (terminal preview)
- KDE Plasma's `plasma-apply-wallpaperimage`
- Python 3 and an internet connection for `wallpick walls`

## Install and use

```sh
./setup.sh
wallpick
wallpick walls
```

By default, the local picker uses `~/Pictures/Wallpapers`. Pass a different library directory (`wallpick /path/to/folder`) or set `WALLPAPER_LIBRARY` to override the default. `wallpick walls` searches the remote catalog by category and filename.

Press **Enter** to set the highlighted still image as the desktop wallpaper, or **Esc** to exit without changing it. Supported formats: JPG, JPEG, PNG, and WebP. This version does not change the lock screen or login screen.

## Remote preview and cache

The remote catalog contains paths and file metadata only. The index is cached for 12 hours. When you highlight an uncached image, the picker downloads that one file and streams byte progress in the preview pane; completed images are cached under `${XDG_CACHE_HOME:-~/.cache}/wallpick/walls/`. Later previews are immediate. Pressing Enter downloads the selected image first if its preview did not finish, then applies the local cached file.

The first preview depends on network speed and image size. The source repository has no declared license; images are not bundled with this tool. See [dharmx/walls](https://github.com/dharmx/walls) for the collection and its source/credit notes.

Chafa auto-detects a terminal graphics protocol when one is supported (Kitty, iTerm2, or Sixel); otherwise it falls back to colored character art. Preview rendering depends on terminal and multiplexer support.

## Verify

```sh
bash -n wallpaper-picker setup.sh
./tests/smoke.sh
```

The tests use mocked commands and do not change the desktop wallpaper. For a live remote check, run `wallpick walls`, wait for the progress indicator and preview, then press Esc. To test applying, press Enter only on an image you want as your desktop wallpaper.
