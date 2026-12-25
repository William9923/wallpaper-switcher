# Wallpaper picker

A small KDE Plasma wallpaper picker: search a local folder with fzf, preview the selected image, and press Enter to apply it to the desktop.

## Requirements

- Bash
- `fzf`
- `chafa` (terminal preview)
- KDE Plasma's `plasma-apply-wallpaperimage`

## Use

```sh
./wallpaper-picker /home/william/Pictures/Wallpapers
```

Type to search filenames and paths. Press **Enter** to set the highlighted still image as the desktop wallpaper, or **Esc** to exit without changing it. Supported formats: JPG, JPEG, PNG, and WebP. This version does not change the lock screen or login screen.

Chafa auto-detects a terminal graphics protocol when one is supported (Kitty, iTerm2, or Sixel); otherwise it falls back to colored character art. Preview rendering depends on terminal and multiplexer support.

## Verify

Run the non-destructive smoke test:

```sh
bash -n wallpaper-picker
./tests/smoke.sh
```

Then, with the requirements installed, launch the picker on a test folder. Move through results and confirm the preview follows the selection; press Esc and confirm the wallpaper remains unchanged. To verify applying, launch it again and press Enter on a wallpaper you are willing to set.
