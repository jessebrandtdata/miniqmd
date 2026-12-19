# How Quarto 1.11.9 renders the samples to gfm

Read off the files in this folder. miniqmd implements against these lines.

- Front matter is removed; the lines it occupied leave the output starting with two blank lines.
- `title:` becomes a `# Title` line at the very top, followed by two blank lines, then the body.
- Echoed code: a fence with a space before the language, ```` ``` python ````, then the code, then ```` ``` ````.
- Printed output: an indented (4-space) code block after the code, separated by a blank line.
- A trailing expression's value: its `repr`, as its own indented code block, after any printed output.
- `output: asis`: printed text goes in as raw markdown. A trailing expression still shows as an
  indented code block (`'a trailing string'`), and pandoc inserts `<!-- -->` before it when a list
  precedes it. miniqmd writes output as ```` ``` ```` fenced blocks instead: the same pandoc document,
  and safe after a list. The comparison drops empty `<!-- -->` comments.
- Inline `` `{python} expr` ``: `str()` of the value, no quotes for strings.
- `include: false`, `eval: false` with `echo: false`, and a chunk with no output and `echo: false`
  leave nothing, and no extra blank lines.
- ```` ```{{python}} ```` (any fence length) shows the chunk unrun: a code block with info `markdown`
  holding ```` ```{python} ````, the lines as written (option lines included), and ```` ``` ````. The
  outer fence is one backtick longer than the longest backtick run inside (so four, here).
- A ```` ```{python} ```` inside another code fence is executed by Quarto, and its output comes out
  mangled. miniqmd warns on it instead of matching.
- Prose is rewrapped at 72 columns and pipe tables are re-padded. Content is unchanged; the comparison
  treats a soft line break as a space.
- Without `from: markdown-smart`, Quarto's reader applies smart punctuation: straight quotes become
  curly, `...` becomes `…`, `--` and `---` become dashes, in prose and in `asis` output, URLs
  included (a `main...branch` compare link breaks). With `from: markdown-smart` the text stays as
  written, which is what miniqmd emits; without it miniqmd warns when such text is present.
- A raw HTML line like `<details><summary>Title</summary>` is split by Quarto into `<details>`,
  `<summary>`, a paragraph with the title, and `</summary>`: layout only, accepted by the
  maintainer for the mango-tree study, and not warned on.
- Found by the final review and now warned on (Quarto 1.11.9 verified): pandoc-only markdown
  (lists or headings without a blank line before them, sub/superscript, citations, spans),
  IPython's pretty printing (sets sorted, containers past 79 columns wrapped), rich display,
  stderr and Python warnings (shown as an output block), inline strings Quarto shows as an
  escaped repr. A trailing `;` suppresses the value, as in Jupyter.
