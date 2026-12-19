import pytest

from miniqmd import Chunk, Markdown, RenderError, parse_document, parse_scalar


def kinds(doc):
    return [type(block).__name__ for block in doc.blocks]


def test_splits_front_matter_markdown_and_chunks():
    doc = parse_document(
        "---\ntitle: T\nexecute:\n  echo: false\n---\nHi\n```{python}\n#| output: asis\nprint(1)\n```\nBye\n", "d.qmd"
    )
    assert doc.meta == {"title": "T", "execute": {"echo": False}}
    assert kinds(doc) == ["Markdown", "Chunk", "Markdown"]
    chunk = doc.blocks[1]
    assert (chunk.engine, chunk.options, chunk.code, chunk.line) == ("python", {"output": "asis"}, "print(1)\n", 7)
    assert doc.warnings == []


def test_scalars():
    assert [parse_scalar(s) for s in ["3", "2.5", "true", "false", "null", "build/x", "'1.0'", '"a b"']] == [
        3, 2.5, True, False, None, "build/x", "1.0", "a b",
    ]


def test_tags_option_is_a_list():
    doc = parse_document("```{python}\n#| tags: [parameters]\nx = 1\n```\n", "d.qmd")
    assert doc.blocks[0].options == {"tags": ["parameters"]}


def test_execute_inline_mapping_in_front_matter():
    doc = parse_document("---\nexecute: {echo: false}\n---\nx\n", "d.qmd")
    assert doc.meta == {"execute": {"echo": False}}


def test_double_brace_chunk_is_shown_not_run():
    doc = parse_document("````{{python}}\n#| echo: false\nx = 1\n````\n", "d.qmd")
    assert kinds(doc) == ["Markdown"]
    assert doc.blocks[0].text == "````markdown\n```{python}\n#| echo: false\nx = 1\n```\n````\n"


def test_chunk_inside_another_fence_warns_and_stays_text():
    doc = parse_document("````\n```{python}\nprint(1)\n```\n````\n", "d.qmd")
    assert kinds(doc) == ["Markdown"]
    assert doc.warnings == [
        "d.qmd:2: a python chunk inside another code fence is not supported; use quarto render for full features"
    ]


def test_plain_fence_mentioning_python_is_text():
    doc = parse_document("```\n{python} is the engine\n```\n", "d.qmd")
    assert kinds(doc) == ["Markdown"] and doc.warnings == []


def test_other_engine_warns_and_is_dropped():
    doc = parse_document("```{r}\n1\n```\n", "d.qmd")
    assert all(isinstance(b, Markdown) and not b.text.strip() for b in doc.blocks)
    assert doc.warnings == ["d.qmd:1: the r engine is not supported; use quarto render for full features"]


def test_unknown_front_matter_key_and_option_warn():
    doc = parse_document("---\nbibliography: x.bib\n---\n```{python}\n#| fig-cap: x\n1\n```\n", "d.qmd")
    assert doc.warnings == [
        "d.qmd:2: front matter key bibliography is not supported; use quarto render for full features",
        "d.qmd:5: chunk option fig-cap is not supported; use quarto render for full features",
    ]


def test_format_other_than_gfm_warns():
    doc = parse_document("---\nformat: html\n---\nx\n", "d.qmd")
    assert doc.warnings == ["d.qmd:2: format html is not supported; use quarto render for full features"]


def test_unclosed_chunk_is_an_error():
    with pytest.raises(RenderError) as err:
        parse_document("text\n```{python}\nprint(1)\n", "d.qmd")
    assert err.value.line == 2


def test_crlf_parses_like_lf():
    lf = "---\ntitle: T\n---\nHi\n```{python}\nprint(1)\n```\n"
    assert parse_document(lf.replace("\n", "\r\n"), "d.qmd") == parse_document(lf, "d.qmd")


def test_from_markdown_smart_is_supported():
    doc = parse_document("---\nfrom: markdown-smart\n---\nx\n", "d.qmd")
    assert doc.meta == {"from": "markdown-smart"} and doc.warnings == []


def test_other_from_value_warns():
    doc = parse_document("---\nfrom: commonmark\n---\nx\n", "d.qmd")
    assert doc.warnings == ["d.qmd:2: from commonmark is not supported; use quarto render for full features"]
