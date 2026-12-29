#!/usr/bin/env bash
# Derives the landing page's screen tour from the reviewed synthetic captures in
# docs/screenshots/: 1600 px wide WebP, metadata stripped. Never capture these
# directly. Run from the repo root after retaking a screenshot it uses.
set -euo pipefail
out=src/accanto/web/frontend/public/screenshots
mkdir -p "$out"
for screen in home inbox review; do
  for theme in light dark; do
    magick "docs/screenshots/$screen-$theme.png" -strip -resize 1600x \
      -quality 82 "$out/$screen-$theme.webp"
  done
done
