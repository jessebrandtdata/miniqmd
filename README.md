# miniqmd

Render a subset of [Quarto](https://quarto.org) `.qmd` documents to markdown with
one stdlib Python file and no Jupyter.

```bash
python miniqmd.py render report.qmd                 # writes report.md
python miniqmd.py render report.qmd -o -            # to stdout
python miniqmd.py render report.qmd -P ref:main     # parameters, Quarto syntax
python miniqmd.py render report.qmd --strict        # fail on any warning
```

A document miniqmd renders without a warning renders to the same content under
`quarto render --to gfm`. Anything outside the subset gets a warning naming it,
and the advice to use `quarto render`.

## The subset

- Front matter: `title`, `format: gfm`, `jupyter`, `execute` defaults, and
  `from: markdown-smart`. Set that last one: without it Quarto curls quotes and
  turns `...` and `--` into typographic characters (URLs included), and miniqmd
  warns wherever that would change the text.
- ```` ```{python} ```` chunks, run in one namespace, in the document's folder.
- Chunk options (`#|` lines, or under `execute`): `echo`, `eval`, `output`
  (`true`, `false`, `asis`), `include`, and `tags: [parameters]`.
- Parameters as in Quarto's Jupyter engine: a chunk tagged `parameters` holds
  defaults; `-P key:value` overrides them.
- Inline expressions: `` `{python} expr` ``.
- ```` ```{{python}} ```` shows a chunk without running it, as in Quarto.

Not supported: a ```` ```{python} ```` chunk inside another code fence (Quarto runs it;
use the double-brace form to show one), other engines, other formats, figures, cross-references,
callouts and other fenced divs, shortcodes, rich display, caching.

## Using it in another repo

Copy `miniqmd.py` in and keep its header. Add a line saying which commit of
this repo it came from.

## License

MIT.
