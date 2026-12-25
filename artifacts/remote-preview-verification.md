# Source plugins and thumbnail-preview verification

## Result

The picker discovers providers from `sources/*.py`; `local` and `walls` are providers. Preview assets and full-resolution assets are separate. No real wallpaper was changed during testing.

## Checks performed

- `bash -n wallpaper-picker setup.sh tests/smoke.sh` — passed.
- `python3 -m unittest discover -s tests -p 'test_*.py' -v` — 6 tests passed. Covers dynamic provider discovery, GitHub tree parsing and cache migration, separate preview/full assets, progress output, and rejection of corrupt full downloads.
- `./tests/smoke.sh` — passed, including local selection/cancel and safe setup-symlink behavior.
- Migrated the existing cached `dharmx/walls` catalog (1,639 entries) to the new provider cache, so the picker can still list it while GitHub's unauthenticated API quota is exhausted.
- Live thumbnail test: fetched a 640×360 WebP via wsrv.nl for `abstract/a_blue_and_orange_background.jpg`. Thumbnail cache: **32,408 bytes**. The **6,026,713-byte** original was absent from the new cache before selection.
- Live apply-path test used a fake fzf selection and mocked Plasma setter. Pressing Enter fetched the full raw GitHub image, verified its Git blob hash, and passed the full local path to the mock setter.
- Fish preview command and a real fzf pseudo-terminal preview both showed the progress/“Preview ready” frame. The automated pseudo-terminal harness did not exit cleanly on Escape, so the real interactive cancel path still needs a manual check.

## Limitations

GitHub's unauthenticated API returned **403 rate limit exceeded** when this test tried to fetch a fresh catalog. Provider parsing/cache behavior is covered by unit tests; the existing cached catalog was migrated instead. The live thumbnail/full-image checks used a known item from that catalog.

Thumbnail previews use the third-party wsrv.nl service. Its privacy and cache tradeoff is documented in the project README.
