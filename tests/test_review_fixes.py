"""Inputs where miniqmd's output differed from Quarto's with no warning (final review)."""

import subprocess
import sys

import pytest

from miniqmd import RenderError, main, parse_document, parse_scalar, render


def warnings_for(tmp_path, text, **kwargs):
    (tmp_path / "d.qmd").write_text(text, encoding="utf-8")
    seen = []
    out = render(tmp_path / "d.qmd", warn=seen.append, **kwargs)
    return out, [message.split(": ", 1)[1].split(" is not supported")[0] for message in seen]


SMART_OFF = "---\nfrom: markdown-smart\n---\n"


# C1: markdown pandoc reads differently from GFM
@pytest.mark.parametrize(
    "text,feature",
    [
        ("Para text\n- a\n- b\n", "a list or heading right after a paragraph line (add a blank line)"),
        ("Text\n# heading\n", "a list or heading right after a paragraph line (add a blank line)"),
        ("Para\n1. one\n", "a list or heading right after a paragraph line (add a blank line)"),
        ("H~2~O\n", "pandoc subscript or superscript"),
        ("2^10^\n", "pandoc subscript or superscript"),
        ("[see @doe]\n", "citation"),
        ("[word]{.smallcaps}\n", "bracketed span"),
    ],
)
def test_pandoc_only_markdown_warns(tmp_path, text, feature):
    _, seen = warnings_for(tmp_path, SMART_OFF + text)
    assert seen == [feature]


def test_pandoc_markdown_in_asis_output_warns(tmp_path):
    _, seen = warnings_for(tmp_path, SMART_OFF + "```{python}\n#| echo: false\n#| output: asis\nprint('Text\\n- a')\n```\n")
    assert seen == ["a list or heading right after a paragraph line (add a blank line)"]


@pytest.mark.parametrize(
    "text",
    ["- a\n- b\n", "Para\n\n- a\n", "## H\n- a\n", "| x |\n| --- |\n", "~~gone~~ and a ~ b\n", "Price 2^3 is 8\n", "`H~2~O`\n"],
)
def test_common_markdown_does_not_warn(tmp_path, text):
    _, seen = warnings_for(tmp_path, SMART_OFF + text)
    assert seen == []


# C2: trailing values that IPython's pretty printer shows differently
@pytest.mark.parametrize("code", ["list(range(40))", "{'pear', 'apple', 'fig'}", "frozenset({'a', 'b'})", "{i: 'x' * 9 for i in range(9)}"])
def test_value_ipython_prints_differently_warns(tmp_path, code):
    _, seen = warnings_for(tmp_path, SMART_OFF + f"```{{python}}\n{code}\n```\n")
    assert seen == ["a value IPython prints differently (print it instead)"]


@pytest.mark.parametrize("code", ["[1, 2, 3]", "{'a': 1}", "set()", "{1}", "'x' * 100"])
def test_short_or_plain_values_do_not_warn(tmp_path, code):
    _, seen = warnings_for(tmp_path, SMART_OFF + f"```{{python}}\n{code}\n```\n")
    assert seen == []


# I3: stderr
def test_stderr_output_warns(tmp_path):
    _, seen = warnings_for(tmp_path, SMART_OFF + "```{python}\nimport sys\nprint('err', file=sys.stderr)\n```\n")
    assert seen == ["output to stderr (warnings, logging)"]


def test_python_warning_warns(tmp_path):
    _, seen = warnings_for(tmp_path, SMART_OFF + "```{python}\nimport warnings\nwarnings.warn('careful')\n```\n")
    assert seen == ["output to stderr (warnings, logging)"]


# I4: trailing semicolon
def test_trailing_semicolon_suppresses_value(tmp_path):
    out, seen = warnings_for(tmp_path, SMART_OFF + "```{python}\n#| echo: false\n1 + 1;\n```\n\nend\n")
    assert out.strip() == "end" and seen == []


def test_semicolon_inside_string_does_not_suppress(tmp_path):
    out, _ = warnings_for(tmp_path, SMART_OFF + "```{python}\n#| echo: false\n'a;'\n```\n")
    assert "'a;'" in out


# I5: inline values
def test_inline_string_with_escapes_warns(tmp_path):
    _, seen = warnings_for(tmp_path, SMART_OFF + "```{python}\n#| echo: false\ns = 'a\\\\b'\n```\n\n`{python} s`\n")
    assert seen == ["an inline value Quarto shows differently (escape characters or a repr)"]


def test_inline_non_string_whose_str_is_not_repr_warns(tmp_path):
    _, seen = warnings_for(tmp_path, SMART_OFF + "```{python}\n#| echo: false\nimport datetime\nd = datetime.date(2026, 1, 2)\n```\n\n`{python} d`\n")
    assert seen == ["an inline value Quarto shows differently (escape characters or a repr)"]


def test_plain_inline_values_do_not_warn(tmp_path):
    out, seen = warnings_for(tmp_path, SMART_OFF + "`{python} 'plain text'` `{python} 3` `{python} 0.5`\n")
    assert seen == [] and out.strip() == "plain text 3 0.5"


# I6: rich display
def test_rich_display_value_warns(tmp_path):
    code = "class M:\n    def _repr_markdown_(self):\n        return '**bold**'\nM()\n"
    _, seen = warnings_for(tmp_path, SMART_OFF + f"```{{python}}\n{code}```\n")
    assert seen == ["rich display (a value with _repr_*_ methods)"]


# I7: YAML scalars
def test_scalar_comments_quotes_and_numbers():
    assert parse_scalar("Report # draft") == "Report"
    assert parse_scalar("a#b") == "a#b"
    assert parse_scalar("'It''s'") == "It's"
    assert parse_scalar('"say \\"hi\\""') == 'say "hi"'
    assert parse_scalar("'x # y'") == "x # y"
    assert [parse_scalar(s) for s in ["Infinity", "nan", "1_000", "0x1f"]] == ["Infinity", "nan", "1_000", "0x1f"]
    assert [parse_scalar(s) for s in ["-3", "+4", "1.5e3", ".5", ".inf", "-.inf"]] == [-3, 4, 1500.0, 0.5, float("inf"), float("-inf")]


def test_option_with_comment(tmp_path):
    out, _ = warnings_for(tmp_path, SMART_OFF + "```{python}\n#| echo: false # hide it\nx = 1\n```\n\nend\n")
    assert out.strip() == "end"


# I8: the title is curled even with from: markdown-smart
def test_smart_title_warns_even_with_markdown_smart(tmp_path):
    _, seen = warnings_for(tmp_path, "---\ntitle: \"Don't panic\"\nfrom: markdown-smart\n---\nx\n")
    assert seen == ["smart punctuation (add from: markdown-smart to keep text as written)"]


# I9: multi-line options
def test_block_list_option():
    doc = parse_document("```{python}\n#| tags:\n#|   - parameters\nx = 1\n```\n", "d.qmd")
    assert doc.blocks[0].options == {"tags": ["parameters"]} and doc.blocks[0].code == "x = 1\n"


def test_unreadable_option_line_warns_and_is_not_code():
    doc = parse_document("```{python}\n#| fig-cap: |\n#|   multi\nx = 1\n```\n", "d.qmd")
    assert doc.blocks[0].code == "x = 1\n"
    assert "d.qmd:3: this chunk option line is not supported; use quarto render for full features" in doc.warnings


# I10: sys.exit in a chunk
def test_sys_exit_in_chunk_is_an_error(tmp_path):
    (tmp_path / "d.qmd").write_text("```{python}\nimport sys\nsys.exit(0)\n```\n")
    with pytest.raises(RenderError):
        render(tmp_path / "d.qmd")
    assert main(["render", str(tmp_path / "d.qmd")]) == 1 and not (tmp_path / "d.md").exists()


# I11: never overwrite the input
def test_refuses_to_overwrite_input(tmp_path):
    (tmp_path / "notes.md").write_text("keep me\n")
    assert main(["render", str(tmp_path / "notes.md")]) == 2
    assert (tmp_path / "notes.md").read_text() == "keep me\n"


# Review Focus 2: stdout in UTF-8 whatever the locale
def test_stdout_is_utf8_regardless_of_locale(tmp_path):
    (tmp_path / "d.qmd").write_text("café\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "miniqmd.py", "render", str(tmp_path / "d.qmd"), "-o", "-"],
        capture_output=True, env={"PYTHONIOENCODING": "ascii", "PATH": "/usr/bin:/bin"},
    )
    assert result.returncode == 0 and result.stdout.decode("utf-8").strip() == "café"


# Spec: the vendored copy carries the MIT notice
def test_header_carries_the_mit_notice():
    head = open("miniqmd.py", encoding="utf-8").read().split('"""', 1)[0]
    assert "The above copyright notice and this permission notice shall be included in all" in head
    assert "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND" in head
