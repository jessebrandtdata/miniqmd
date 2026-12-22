"""The minors the final review deferred: each was a wrong or silent result on an edge input."""

import pytest

from miniqmd import ParameterError, RenderError, StrictError, render

SMART_OFF = "---\nfrom: markdown-smart\n---\n"
SMART = "smart punctuation (add from: markdown-smart to keep text as written)"


def rendered(tmp_path, text, name="d.qmd", **kwargs):
    (tmp_path / name).write_text(text, encoding="utf-8")
    seen = []
    out = render(tmp_path / name, warn=seen.append, **kwargs)
    return out, [message.split(": ", 1)[1].split(" is not supported")[0] for message in seen]


def test_utf8_bom_before_front_matter(tmp_path):
    out, seen = rendered(tmp_path, "\ufeff---\nfrom: markdown-smart\n---\nIt's here.\n")
    assert out == "It's here.\n" and seen == []


def test_unclosed_escaped_chunk_is_an_error(tmp_path):
    with pytest.raises(RenderError) as err:
        rendered(tmp_path, "intro\n\n```{{python}}\nx = 1\ny = 2\n")
    assert err.value.line == 3


def test_printed_leading_blank_lines_are_dropped(tmp_path):
    out, _ = rendered(tmp_path, SMART_OFF + "```{python}\n#| echo: false\nprint('\\n\\nleading')\n```\n")
    assert out == "```\nleading\n```\n"


def test_printed_blank_lines_only_show_nothing(tmp_path):
    out, _ = rendered(tmp_path, SMART_OFF + "A\n\n```{python}\n#| echo: false\nprint()\n```\n\nB\n")
    assert out == "A\n\nB\n"


def test_smart_check_reads_indented_list_paragraphs(tmp_path):
    _, seen = rendered(tmp_path, "- item\n\n    It's the second paragraph of the item.\n")
    assert seen == [SMART]


def test_smart_check_still_skips_indented_code(tmp_path):
    _, seen = rendered(tmp_path, "Plain.\n\n    it's code\n")
    assert seen == []


def test_smart_check_reads_text_between_bare_angle_brackets(tmp_path):
    _, seen = rendered(tmp_path, 'Compare x < "y" > z.\n')
    assert seen == [SMART]


def test_smart_check_skips_html_tags_and_autolinks(tmp_path):
    _, seen = rendered(tmp_path, '<a href="x">link</a> and <https://x.org/a...b>\n')
    assert seen == []


def test_pandoc_check_reads_indented_list_paragraphs(tmp_path):
    _, seen = rendered(tmp_path, SMART_OFF + "- item\n\n    H~2~O in a list paragraph.\n")
    assert seen == ["pandoc subscript or superscript"]


def test_tags_must_name_parameters_exactly(tmp_path):
    text = "```{python}\n#| tags: myparameters\n#| echo: false\nx = 1\n```\n"
    with pytest.raises(ParameterError):
        rendered(tmp_path, text, params={"x": 2})


def test_tags_as_a_plain_string_parameters(tmp_path):
    text = SMART_OFF + "```{python}\n#| tags: parameters\n#| echo: false\nx = 1\n```\n\n`{python} x`\n"
    out, _ = rendered(tmp_path, text, params={"x": 2})
    assert out.strip() == "2"


def test_helper_modules_do_not_leak_between_renders(tmp_path):
    for name, value in (("one", 1), ("two", 2)):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "shared_helper_mqmd.py").write_text(f"VALUE = {value}\n")
        (folder / "d.qmd").write_text(
            SMART_OFF + "```{python}\n#| echo: false\nfrom shared_helper_mqmd import VALUE\n```\n\n`{python} VALUE`\n"
        )
    assert render(tmp_path / "one" / "d.qmd").strip() == "1"
    assert render(tmp_path / "two" / "d.qmd").strip() == "2"


def test_strict_fails_before_running_chunks_on_parse_warnings(tmp_path):
    marker = tmp_path / "ran"
    text = SMART_OFF + "{{< include x.qmd >}}\n\n```{python}\nopen(" + repr(str(marker)) + ", 'w').close()\n```\n"
    with pytest.raises(StrictError):
        rendered(tmp_path, text, strict=True)
    assert not marker.exists()


def test_module_cleanup_matches_the_folder_not_a_prefix(tmp_path):
    import sys

    (tmp_path / "doc").mkdir()
    (tmp_path / "doc2").mkdir()
    (tmp_path / "doc2" / "sibling_mqmd.py").write_text("V = 1\n")
    sys.path.insert(0, str(tmp_path / "doc2"))
    try:
        (tmp_path / "doc" / "d.qmd").write_text(SMART_OFF + "```{python}\n#| echo: false\nimport sibling_mqmd\n```\n")
        render(tmp_path / "doc" / "d.qmd")
        assert "sibling_mqmd" in sys.modules
    finally:
        sys.path.remove(str(tmp_path / "doc2"))
        sys.modules.pop("sibling_mqmd", None)
