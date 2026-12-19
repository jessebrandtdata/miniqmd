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
