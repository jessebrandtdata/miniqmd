# miniqmd

One stdlib Python file, `miniqmd.py`, that renders a subset of Quarto `.qmd` to
markdown without Jupyter. Other repos vendor the file.

Design: `specs:miniqmd/specs/2026-12-19-miniqmd-design.md`.

## The rule

Nothing miniqmd accepts may render differently under `quarto render --to gfm`.
When unsure how Quarto renders something, render it with Quarto and match. A
feature outside the subset gets a warning (`{file}:{line}: {feature} is not
supported; use quarto render for full features`), never a silent difference.

## Dependencies

- Runtime: none. Stdlib only, Python >= 3.10. Keep it one file.
- Dev: pytest, jupyter and papermill (Quarto needs both for the live comparison tests and `-P`), via uv.

## Tests

`./check` runs everything: with uv through the dev group, without it (the exo-watch check box) through the system `python3 -m pytest`, where the live Quarto comparison skips.

- `tests/samples/*.qmd` with `tests/expected/*.md`: Quarto's own output for each
  sample, committed, with the Quarto version in `tests/expected/QUARTO_VERSION`.
  miniqmd is tested against these everywhere.
- `tests/test_quarto_parity.py` renders the samples with live Quarto and compares
  pandoc ASTs. It skips where `quarto` or Jupyter is missing.
- Refresh the committed references with `tools/render_references.sh` after a
  Quarto upgrade, and read the diff.

## Vendoring

Copy `miniqmd.py` into the consuming repo, keep its license header, and add a
line under it: `Vendored from https://github.com/jessebrandtdata/miniqmd at
<full sha>. Edit it there, not here.` Updating is copying it again.
