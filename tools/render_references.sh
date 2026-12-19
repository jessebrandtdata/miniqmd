#!/usr/bin/env bash
# Render every tests/samples/*.qmd with real Quarto into tests/expected/.
# Needs quarto on PATH and `uv sync --group dev` (for Jupyter). Renders in a temp
# copy so Quarto's side files never land in the repo.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
QUARTO_PYTHON=$(cd "$root" && uv run --group dev python -c 'import sys; print(sys.executable)')
export QUARTO_PYTHON
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for doc in "$root"/tests/samples/*.qmd; do
  name=$(basename "$doc" .qmd)
  cp "$doc" "$work/"
  args=()
  if [ -f "$root/tests/samples/$name.args" ]; then
    while read -r line; do [ -n "$line" ] && args+=(-P "$line"); done < "$root/tests/samples/$name.args"
  fi
  (cd "$work" && quarto render "$name.qmd" --to gfm --output - ${args[@]+"${args[@]}"} 2>/dev/null) > "$root/tests/expected/$name.md"
  echo "rendered $name"
done
quarto --version > "$root/tests/expected/QUARTO_VERSION"
