import os
import sys

import pytest
from conftest import EXPECTED, SAMPLE_NAMES, SAMPLES, normalize_text, sample_params

from miniqmd import RenderError, StrictError, parse_param, render


@pytest.mark.parametrize("name", SAMPLE_NAMES)
def test_matches_quarto_reference_text(name):
    out = render(SAMPLES / f"{name}.qmd", params=sample_params(name))
    assert normalize_text(out) == normalize_text((EXPECTED / f"{name}.md").read_text(encoding="utf-8"))


def test_parse_param():
    assert parse_param("ref:build/x") == ("ref", "build/x")
    assert parse_param("count:3") == ("count", 3)
    assert parse_param("url:http://x") == ("url", "http://x")


def test_echo_false_chunk_with_no_output_leaves_no_gap(tmp_path):
    (tmp_path / "d.qmd").write_text("---\nexecute:\n  echo: false\n---\nA\n\n```{python}\nx = 1\n```\n\nB\n")
    assert render(tmp_path / "d.qmd").strip() == "A\n\nB"


def test_asis_text_is_inserted_as_written(tmp_path):
    (tmp_path / "d.qmd").write_text("A\n\n```{python}\n#| echo: false\n#| output: asis\nprint('| x |')\nprint('| --- |')\n```\n\nB\n")
    assert render(tmp_path / "d.qmd").strip() == "A\n\n| x |\n| --- |\n\nB"


def test_utf8_regardless_of_locale(tmp_path, monkeypatch):
    monkeypatch.setenv("LC_ALL", "C")
    (tmp_path / "d.qmd").write_text(
        "café\n```{python}\n#| echo: false\n#| output: asis\nprint('naïve')\n```\n", encoding="utf-8"
    )
    out = render(tmp_path / "d.qmd")
    assert "café" in out and "naïve" in out


def test_restores_cwd_and_sys_path_after_error(tmp_path):
    (tmp_path / "d.qmd").write_text("```{python}\nimport os\nos.chdir('/')\nraise ValueError('boom')\n```\n")
    cwd, path = os.getcwd(), list(sys.path)
    with pytest.raises(RenderError) as err:
        render(tmp_path / "d.qmd")
    assert "d.qmd:1" in str(err.value) and "boom" in str(err.value)
    assert (os.getcwd(), sys.path) == (cwd, path)


def test_imports_helper_next_to_document(tmp_path):
    (tmp_path / "helper_mqmd.py").write_text("VALUE = 42\n")
    (tmp_path / "d.qmd").write_text("```{python}\n#| echo: false\nfrom helper_mqmd import VALUE\n```\n\nv=`{python} VALUE`\n")
    assert "v=42" in render(tmp_path / "d.qmd")


def test_inline_error_names_its_line(tmp_path):
    (tmp_path / "d.qmd").write_text("ok\n\nbad `{python} missing_name`\n")
    with pytest.raises(RenderError) as err:
        render(tmp_path / "d.qmd")
    assert err.value.line == 3 and "missing_name" in str(err.value)


def test_params_override_defaults_after_parameters_chunk(tmp_path):
    (tmp_path / "d.qmd").write_text("```{python}\n#| tags: [parameters]\n#| echo: false\nref = 'main'\n```\n\n`{python} ref`\n")
    assert render(tmp_path / "d.qmd", params={"ref": "dev"}).strip() == "dev"
    assert render(tmp_path / "d.qmd").strip() == "main"


def test_params_without_parameters_chunk(tmp_path):
    (tmp_path / "d.qmd").write_text("hi\n")
    with pytest.raises(RenderError, match="no chunk tagged parameters"):
        render(tmp_path / "d.qmd", params={"x": 1})


def test_strict_raises_after_render(tmp_path):
    (tmp_path / "d.qmd").write_text("```{r}\n1\n```\n")
    seen = []
    with pytest.raises(StrictError) as err:
        render(tmp_path / "d.qmd", strict=True, warn=seen.append)
    assert err.value.warnings == seen and len(seen) == 1
