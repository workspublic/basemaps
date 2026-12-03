#!/bin/sh
# Opens a style in Maputnik, editing the file in place.
#
#   pnpm maputnik <style>       e.g. pnpm maputnik dataviz-dark
#
# Maputnik saves every change straight to <style>/style.json, and reloads when
# something else (an editor, Claude) changes the file. Run `pnpm fmt` before
# committing: Maputnik's saves reformat the whole file.
set -eu

# Maputnik publishes only a moving `main` tag, so pin the image by digest.
# Built 2026-12-02, Maputnik 3.1.0. Intel-only; runs under emulation on Apple silicon.
IMAGE="ghcr.io/maplibre/maputnik@sha256:0642e2f63f77e7d52e08eb8e1b5b8d4f94534665bc9acf1239f1e1938233d6c1"
PORT="${MAPUTNIK_PORT:-8888}"

style="${1:?usage: pnpm maputnik <style>}"
dir="$(cd "$(dirname "$0")/.." && pwd)/$style"
if [ ! -f "$dir/style.json" ]; then
  echo "No style at $dir/style.json" >&2
  exit 1
fi

echo "Maputnik is editing $style/style.json at http://localhost:$PORT (Ctrl+C to stop)"
exec docker run --rm -it --platform linux/amd64 -p "$PORT:8000" -v "$dir:/style" "$IMAGE" \
  --file /style/style.json --watch --no-browser
