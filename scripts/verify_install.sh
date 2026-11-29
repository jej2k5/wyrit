#!/usr/bin/env bash
set -eu

checkout=$(cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/wyrit-install.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT

export HOME="$work/home"
export XDG_CONFIG_HOME="$HOME/.config"
export XDG_DATA_HOME="$HOME/.local/share"
export XDG_CACHE_HOME="$HOME/.cache"
export XDG_BIN_HOME="$HOME/.local/bin"
export UV_TOOL_DIR="$XDG_DATA_HOME/uv/tools"
export UV_TOOL_BIN_DIR="$XDG_BIN_HOME"
export UV_CACHE_DIR="$XDG_CACHE_HOME/uv"
export UV_PYTHON_INSTALL_DIR="$XDG_DATA_HOME/uv/python"
export UV_UNMANAGED_INSTALL="$XDG_BIN_HOME"
export npm_config_cache="$XDG_CACHE_HOME/npm"
mkdir -p "$HOME"
cd "$HOME"

if ! npx --yes "$checkout" --yes --print --no-open "$@"; then
    echo "FAIL Wyrit install or setup preview failed." >&2
    exit 1
fi
echo "PASS Wyrit installed and setup preview completed."

if PATH="$UV_TOOL_BIN_DIR:$PATH" "$UV_TOOL_BIN_DIR/wyrit" doctor; then
    echo "PASS wyrit doctor."
else
    echo "FAIL wyrit doctor. Review the checks above." >&2
    exit 1
fi
