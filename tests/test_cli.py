import pytest

from miniqmd import main


def test_cli_writes_md_next_to_input(tmp_path):
    (tmp_path / "d.qmd").write_text("hi\n")
    assert main(["render", str(tmp_path / "d.qmd")]) == 0
    assert (tmp_path / "d.md").read_text().strip() == "hi"


def test_cli_output_path(tmp_path):
    (tmp_path / "d.qmd").write_text("hi\n")
    assert main(["render", str(tmp_path / "d.qmd"), "-o", str(tmp_path / "OUT.md")]) == 0
    assert (tmp_path / "OUT.md").read_text().strip() == "hi"


def test_cli_stdout_and_params(tmp_path, capsys):
    (tmp_path / "d.qmd").write_text(
        "```{python}\n#| tags: [parameters]\n#| echo: false\nref = 'main'\n```\n\n`{python} ref`\n"
    )
    assert main(["render", str(tmp_path / "d.qmd"), "-o", "-", "-P", "ref:build/x"]) == 0
    assert "build/x" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [["render"], ["render", "missing.qmd"], ["render", "{doc}", "-P", "nocolon"], ["bogus", "{doc}"]],
)
def test_cli_usage_errors(tmp_path, argv):
    (tmp_path / "d.qmd").write_text("hi\n")
    assert main([a.replace("{doc}", str(tmp_path / "d.qmd")) for a in argv]) == 2


def test_cli_params_without_parameters_chunk_is_usage_error(tmp_path):
    (tmp_path / "d.qmd").write_text("hi\n")
    assert main(["render", str(tmp_path / "d.qmd"), "-o", "-", "-P", "x:1"]) == 2


def test_cli_chunk_error_exits_1(tmp_path, capsys):
    (tmp_path / "d.qmd").write_text("```{python}\nraise ValueError('boom')\n```\n")
    assert main(["render", str(tmp_path / "d.qmd"), "-o", "-"]) == 1
    assert "boom" in capsys.readouterr().err


def test_cli_strict(tmp_path):
    (tmp_path / "d.qmd").write_text("{{< x >}}\n")
    assert main(["render", str(tmp_path / "d.qmd"), "-o", "-"]) == 0
    assert main(["render", str(tmp_path / "d.qmd"), "-o", "-", "--strict"]) == 1
    assert not (tmp_path / "d.md").exists()
