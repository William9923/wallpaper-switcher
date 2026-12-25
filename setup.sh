#!/usr/bin/env bash
set -euo pipefail

: "${HOME:?HOME is not set}"
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
source="$script_dir/wallpaper-picker"
bin_dir="$HOME/.local/bin"
target="$bin_dir/wallpick"

if [[ ! -x $source ]]; then
  printf 'Picker is missing or not executable: %s\n' "$source" >&2
  exit 1
fi

mkdir -p -- "$bin_dir"
if [[ -L $target ]]; then
  if [[ $(readlink -- "$target") != "$source" ]]; then
    printf 'Refusing to replace existing symlink: %s\n' "$target" >&2
    exit 1
  fi
elif [[ -e $target ]]; then
  printf 'Refusing to overwrite existing file: %s\n' "$target" >&2
  exit 1
else
  ln -s -- "$source" "$target"
fi

printf 'Installed: %s -> %s\n' "$target" "$source"
case ":${PATH:-}:" in
  *":$bin_dir:"*) ;;
  *) printf 'Add it to Fish PATH with: fish_add_path -U "%s"\n' "$bin_dir" ;;
esac
