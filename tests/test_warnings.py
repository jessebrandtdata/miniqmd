import pytest

from miniqmd import render


@pytest.mark.parametrize(
    "text,feature",
    [
        ("{{< include x.qmd >}}\n", "shortcode"),
        ("![A](a.png){#fig-a}\n", "cross-reference label"),
        ("See @fig-a.\n", "cross-reference"),
        ("::: {.callout-note}\nx\n:::\n", "fenced div"),
        ("```{python}\n#| error: true\n1\n```\n", "chunk option error"),
    ],
)
def test_warns(tmp_path, text, feature):
    (tmp_path / "d.qmd").write_text(text)
    seen = []
    render(tmp_path / "d.qmd", warn=seen.append)
    line = 2 if feature == "chunk option error" else 1
    assert seen == [f"{tmp_path / 'd.qmd'}:{line}: {feature} is not supported; use quarto render for full features"]


def test_syntax_inside_code_fence_or_span_does_not_warn(tmp_path):
    (tmp_path / "d.qmd").write_text("```\n{{< x >}} @fig-a\n:::\n```\n\nInline `{{< x >}}` and `@fig-a`.\n")
    seen = []
    render(tmp_path / "d.qmd", warn=seen.append)
    assert seen == []


def test_email_address_is_not_a_cross_reference(tmp_path):
    (tmp_path / "d.qmd").write_text("Mail someone@fig-example.org.\n")
    seen = []
    render(tmp_path / "d.qmd", warn=seen.append)
    assert seen == []


SMART = "smart punctuation (add from: markdown-smart to keep text as written) is not supported; use quarto render for full features"


@pytest.mark.parametrize("text", ['Say "hi".\n', "It's here.\n", "Wait...\n", "a -- b\n"])
def test_smart_punctuation_warns_without_from_markdown_smart(tmp_path, text):
    (tmp_path / "d.qmd").write_text(text)
    seen = []
    render(tmp_path / "d.qmd", warn=seen.append)
    assert seen == [f"{tmp_path / 'd.qmd'}:1: {SMART}"]


def test_smart_punctuation_in_asis_output_warns(tmp_path):
    (tmp_path / "d.qmd").write_text("```{python}\n#| echo: false\n#| output: asis\nprint('a...b')\n```\n")
    seen = []
    render(tmp_path / "d.qmd", warn=seen.append)
    assert seen == [f"{tmp_path / 'd.qmd'}:1: {SMART}"]


def test_smart_punctuation_in_code_does_not_warn(tmp_path):
    (tmp_path / "d.qmd").write_text("Plain.\n\n```{python}\nprint(\"it's...\")\n```\n\nAnd `a -- b`.\n")
    seen = []
    render(tmp_path / "d.qmd", warn=seen.append)
    assert seen == []


def test_from_markdown_smart_silences_it(tmp_path):
    (tmp_path / "d.qmd").write_text("---\nfrom: markdown-smart\n---\nIt's \"here\"... -- ok\n")
    seen = []
    render(tmp_path / "d.qmd", warn=seen.append)
    assert seen == []


@pytest.mark.parametrize("text", ["| a | b |\n| --- | ---: |\n| 1 | 2 |\n", "Above.\n\n---\n\nBelow.\n", "|:--|--:|\n"])
def test_table_rules_and_thematic_breaks_are_not_smart_punctuation(tmp_path, text):
    (tmp_path / "d.qmd").write_text(text)
    seen = []
    render(tmp_path / "d.qmd", warn=seen.append)
    assert seen == []
