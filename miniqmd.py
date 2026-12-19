# miniqmd: render a subset of Quarto .qmd to markdown, with no Jupyter.
# https://github.com/jessebrandtdata/miniqmd
#
# MIT License. Copyright (c) 2026 miniqmd contributors.
# Permission is hereby granted, free of charge, to any person obtaining a copy of
# this software, to deal in it without restriction, subject to including this
# notice. The full license text is in LICENSE in the source repo. THE SOFTWARE IS
# PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
"""Render a subset of Quarto .qmd documents to markdown, with no Jupyter.

Anything miniqmd renders without a warning renders to the same content under
`quarto render --to gfm`. Anything outside the subset gets a warning that says to
use quarto render for full features.

    python miniqmd.py render DOC.qmd [-o OUT.md | -o -] [-P key:value ...] [--strict]
"""
