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
IFS= read -r selected || exit 1
printf '%s\n' "$selected"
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

printf 'Smoke tests passed.\n'
