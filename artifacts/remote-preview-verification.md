# Remote preview verification

## Result

The remote catalog and lazy image-preview flow passed automated and live-source checks. No real wallpaper was changed. All downloaded test images and index files were stored in a temporary cache and removed after testing.

## Checks performed

- `bash -n wallpaper-picker setup.sh tests/smoke.sh` — passed.
- `python3 -m unittest discover -s tests -p 'test_*.py' -v` — 3 tests passed. Covers safe catalog filtering, Git blob size/hash validation, cache reuse, progress completion, and rejection of corrupt downloads.
- `./tests/smoke.sh` — passed. Covers local selection/cancel behavior and safe, repeatable setup symlink creation.
- Live GitHub catalog fetch — indexed 1,639 still-image entries at commit `e8d8a42e4fbecb2cf9619995edbc7ce19610bbd8` without cloning image blobs.
- Live remote preview — fetched `abstract/a_blue_and_orange_background.jpg` (6,026,713 bytes), verified it against GitHub's Git blob SHA, observed 2 progress updates, and rendered it with Chafa. The preview command was invoked through Fish.
- Remote selection/apply path — exercised `wallpick walls` with a fake fzf selector and mocked `plasma-apply-wallpaperimage`; it selected the cached image and passed its local path to the setter.

## Not covered

A fully interactive terminal session was not cleanly automated: the pseudo-terminal harness captured the fzf progress output but did not reliably exit on Escape. Please manually run `wallpick walls` and press Escape to verify the experience in your actual Alacritty/tmux setup. Applying to Plasma was intentionally mocked to avoid changing your desktop.
