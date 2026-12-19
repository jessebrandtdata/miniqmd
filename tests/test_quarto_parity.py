"""miniqmd against live Quarto: both renders must parse to the same pandoc document.

Skipped where quarto or Jupyter is missing; the committed-reference tests in
test_render.py still run there.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest
from conftest import EXPECTED, SAMPLE_NAMES, SAMPLES, sample_params

from miniqmd import render

QUARTO = shutil.which("quarto")
pytestmark = pytest.mark.skipif(
    not QUARTO or importlib.util.find_spec("jupyter_core") is None or importlib.util.find_spec("papermill") is None,
    reason="needs quarto, jupyter and papermill; the committed-reference tests still ran",
)


def _simplify(node):
    """Pandoc AST with the differences that carry no content removed."""
    if isinstance(node, list):
        out = []
        for item in node:
            if isinstance(item, dict) and item.get("t") == "RawBlock" and item["c"][1].strip() == "<!-- -->":
                continue
            out.append(_simplify(item))
        return out
    if isinstance(node, dict):
        if node.get("t") == "SoftBreak":
            return {"t": "Space"}
        if node.get("t") == "CodeBlock":
            # Quarto's indented blocks and miniqmd's fences both parse to CodeBlock; fences add no attributes here.
            (ident, classes, attrs), text = node["c"]
            return {"t": "CodeBlock", "c": [classes, text.rstrip("\n")]}
        return {key: _simplify(value) for key, value in node.items()}
    return node


def pandoc_blocks(markdown):
    out = subprocess.run(
        [QUARTO, "pandoc", "-f", "gfm", "-t", "json"], input=markdown, capture_output=True, text=True, check=True
    ).stdout
    return _simplify(json.loads(out)["blocks"])


def quarto_render(name, tmp_path):
    shutil.copy(SAMPLES / f"{name}.qmd", tmp_path)
    command = [QUARTO, "render", f"{name}.qmd", "--to", "gfm", "--output", "-"]
    for key, value in (sample_params(name) or {}).items():
        command += ["-P", f"{key}:{value}"]
    env = {**os.environ, "QUARTO_PYTHON": sys.executable}
    return subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, check=True, env=env).stdout


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_same_pandoc_document_as_quarto(name, tmp_path):
    ours = render(SAMPLES / f"{name}.qmd", params=sample_params(name), strict=True)
    assert pandoc_blocks(ours) == pandoc_blocks(quarto_render(name, tmp_path))


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_committed_references_are_current(name, tmp_path):
    committed = (EXPECTED / f"{name}.md").read_text(encoding="utf-8")
    assert pandoc_blocks(quarto_render(name, tmp_path)) == pandoc_blocks(committed)
