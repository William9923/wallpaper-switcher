#!/usr/bin/env bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
library="$tmp/library with spaces"
bin="$tmp/bin"
mkdir -p "$library" "$bin"
: > "$library/z.jpg"
: > "$library/a image.png"
: > "$library/ignore.txt"

cat > "$bin/fzf" <<'MOCK'
#!/usr/bin/env bash
if [[ ${FAKE_FZF_CANCEL:-0} == 1 ]]; then
  exit 130
fi
mapfile -t rows
((${#rows[@]})) || exit 1
printf '%s\n' "${rows[0]}"
MOCK
cat > "$bin/chafa" <<'MOCK'
#!/usr/bin/env bash
exit 0
MOCK
cat > "$bin/plasma-apply-wallpaperimage" <<'MOCK'
#!/usr/bin/env bash
printf '%s\n' "$1" > "$APPLY_LOG"
MOCK
chmod +x "$bin"/*

export PATH="$bin:$PATH"
export APPLY_LOG="$tmp/applied"
"$script_dir/wallpaper-picker" "$library"
[[ $(<"$APPLY_LOG") == "$library/a image.png" ]]

rm "$APPLY_LOG"
FAKE_FZF_CANCEL=1 "$script_dir/wallpaper-picker" "$library"
[[ ! -e $APPLY_LOG ]]

mkdir "$tmp/empty"
if "$script_dir/wallpaper-picker" "$tmp/empty" >/dev/null 2>&1; then
  printf 'Expected an empty library to fail.\n' >&2
  exit 1
fi
[[ ! -e $APPLY_LOG ]]

install_home="$tmp/install-home"
HOME=$install_home "$script_dir/setup.sh" >/dev/null
[[ $(readlink "$install_home/.local/bin/wallpick") == "$script_dir/wallpaper-picker" ]]
HOME=$install_home "$script_dir/setup.sh" >/dev/null

conflict_home="$tmp/conflict-home"
mkdir -p "$conflict_home/.local/bin"
printf 'keep me\n' > "$conflict_home/.local/bin/wallpick"
if HOME=$conflict_home "$script_dir/setup.sh" >/dev/null 2>&1; then
  printf 'Expected setup to refuse an existing file.\n' >&2
  exit 1
fi
[[ $(<"$conflict_home/.local/bin/wallpick") == 'keep me' ]]

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s "$script_dir/tests" -p 'test_*.py'
printf 'Smoke tests passed.\n'
