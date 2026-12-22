# miniqmd: render a subset of Quarto .qmd to markdown, with no Jupyter.
# https://github.com/jessebrandtdata/miniqmd
#
# MIT License
#
# Copyright (c) 2026 miniqmd contributors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
"""Render a subset of Quarto .qmd documents to markdown, with no Jupyter.

Anything miniqmd renders without a warning renders to the same content under
`quarto render --to gfm`. Anything outside the subset gets a warning that says to
use quarto render for full features.

    python miniqmd.py render DOC.qmd [-o OUT.md | -o -] [-P key:value ...] [--strict]
"""


import ast
import contextlib
import io
import os
import re
import sys
import traceback
import warnings as pywarnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

UNSUPPORTED = "{file}:{line}: {feature} is not supported; use quarto render for full features"
FRONT_MATTER_KEYS = {"title", "format", "jupyter", "execute", "from"}
CHUNK_OPTIONS = {"echo", "eval", "output", "include", "tags"}
FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})\s*(.*?)\s*$")
CHUNK_INFO_RE = re.compile(r"^\{([A-Za-z0-9_]+)(?:[\s,][^}]*)?\}$")
ESCAPED_INFO_RE = re.compile(r"^\{\{([A-Za-z0-9_]+)(?:[\s,][^}]*)?\}\}$")
OPTION_RE = re.compile(r"^#\|\s*([\w-]+)\s*:\s*(.*?)\s*$")
LIST_ITEM_RE = re.compile(r"^#\|\s+-\s+(.*?)\s*$")
CODE_SPAN_RE = re.compile(r"(`+).+?\1")
QUARTO_SYNTAX = (
    (re.compile(r"\{\{<"), "shortcode"),
    (re.compile(r"\{#(?:fig|tbl|sec|eq|lst)-"), "cross-reference label"),
    (re.compile(r"(?<![\w.@])@(?:fig|tbl|sec|eq|lst)-"), "cross-reference"),
    (re.compile(r"^ {0,3}:{3,}\s*[^\s:]"), "fenced div"),
)


def _scan_syntax(line: str, number: int, file: str, warnings: list) -> None:
    """Warn on Quarto markdown syntax miniqmd passes through but Quarto would transform."""
    bare = CODE_SPAN_RE.sub("", line)
    for pattern, feature in QUARTO_SYNTAX:
        if pattern.search(bare):
            warnings.append(UNSUPPORTED.format(file=file, line=number, feature=feature))


class RenderError(Exception):
    """A document that cannot be rendered. `line` is 1-based, or 0 for the whole document."""

    def __init__(self, message: str, line: int = 0):
        super().__init__(message)
        self.line = line


@dataclass
class Markdown:
    text: str
    line: int


@dataclass
class Chunk:
    engine: str
    options: dict
    code: str
    line: int


@dataclass
class Document:
    meta: dict
    blocks: list
    warnings: list = field(default_factory=list)


INT_RE = re.compile(r"^[-+]?[0-9]+$")
FLOAT_RE = re.compile(r"^[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?$")
INF_RE = re.compile(r"^([-+]?)\.(inf|Inf|INF)$")
DOUBLE_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}


def _strip_comment(text: str) -> str:
    """Drop a YAML comment: a # at the start or after whitespace, outside quotes."""
    quote = None
    for index, char in enumerate(text):
        if quote:
            if char == "\\" and quote == '"':
                continue
            if char == quote:
                quote = None
        elif char in "'\"" and (index == 0 or text[:index].strip() == ""):
            quote = char
        elif char == "#" and (index == 0 or text[index - 1].isspace()):
            return text[:index]
    return text


def parse_scalar(text: str):
    """Read a YAML scalar the way Quarto reads -P values and simple front matter."""
    text = _strip_comment(text).strip()
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return re.sub(r"\\(.)", lambda m: DOUBLE_ESCAPES.get(m.group(1), "\\" + m.group(1)), text[1:-1])
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if text in ("null", "Null", "NULL", "~", ""):
        return None
    if text.startswith("[") and text.endswith("]"):
        return [parse_scalar(item) for item in text[1:-1].split(",") if item.strip()]
    if INT_RE.match(text):
        return int(text)
    if FLOAT_RE.match(text):
        return float(text)
    infinity = INF_RE.match(text)
    if infinity:
        return float(infinity.group(1) + "inf")
    if text in (".nan", ".NaN", ".NAN"):
        return float("nan")
    return text


def _parse_mapping(text: str) -> dict | None:
    """`{a: 1, b: x}` flow mapping, one level deep; None if it isn't one."""
    text = text.strip()
    if not (text.startswith("{") and text.endswith("}")):
        return None
    mapping = {}
    for item in text[1:-1].split(","):
        if not item.strip():
            continue
        key, sep, value = item.partition(":")
        if not sep:
            return None
        mapping[key.strip()] = parse_scalar(value)
    return mapping


def _check_options(options: dict, where: list, file: str, warnings: list) -> None:
    for key, line in where:
        if key not in CHUNK_OPTIONS:
            warnings.append(UNSUPPORTED.format(file=file, line=line, feature=f"chunk option {key}"))


def _parse_front_matter(lines: list, file: str, warnings: list) -> dict:
    """lines are (number, text) pairs between the --- markers."""
    meta, i = {}, 0
    while i < len(lines):
        number, text = lines[i]
        i += 1
        if not text.strip() or text.lstrip().startswith("#"):
            continue
        match = re.match(r"^([\w-]+)\s*:\s*(.*?)\s*$", text)
        if not match or text[0].isspace():
            warnings.append(UNSUPPORTED.format(file=file, line=number, feature="this front matter line"))
            continue
        key, value = match.groups()
        if key not in FRONT_MATTER_KEYS:
            warnings.append(UNSUPPORTED.format(file=file, line=number, feature=f"front matter key {key}"))
            while i < len(lines) and lines[i][1][:1].isspace():
                i += 1
            continue
        if key == "execute":
            nested = _parse_mapping(value) if value else {}
            where = []
            if nested is None:
                warnings.append(UNSUPPORTED.format(file=file, line=number, feature="this execute value"))
                nested = {}
            else:
                where = [(k, number) for k in nested]
            while i < len(lines) and lines[i][1][:1].isspace():
                sub_number, sub = lines[i]
                i += 1
                if not sub.strip():
                    continue
                sub_match = re.match(r"^\s+([\w-]+)\s*:\s*(.*?)\s*$", sub)
                if not sub_match:
                    warnings.append(UNSUPPORTED.format(file=file, line=sub_number, feature="this execute value"))
                    continue
                nested[sub_match.group(1)] = parse_scalar(sub_match.group(2))
                where.append((sub_match.group(1), sub_number))
            _check_options(nested, where, file, warnings)
            meta["execute"] = {k: v for k, v in nested.items() if k in CHUNK_OPTIONS}
            continue
        if i < len(lines) and lines[i][1][:1].isspace() and lines[i][1].strip():
            warnings.append(UNSUPPORTED.format(file=file, line=lines[i][0], feature=f"a nested value for {key}"))
            while i < len(lines) and lines[i][1][:1].isspace():
                i += 1
            continue
        meta[key] = parse_scalar(value)
        if key == "format" and meta[key] != "gfm":
            warnings.append(UNSUPPORTED.format(file=file, line=number, feature=f"format {meta[key]}"))
        if key == "from" and meta[key] != "markdown-smart":
            warnings.append(UNSUPPORTED.format(file=file, line=number, feature=f"from {meta[key]}"))
    return meta


def _closes(line: str, char: str, length: int) -> bool:
    match = FENCE_RE.match(line)
    return bool(match) and match.group(2)[0] == char and len(match.group(2)) >= length and not match.group(3)


def parse_document(text: str, name: str) -> Document:
    """Split a .qmd into front matter, markdown and Python chunks."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    warnings, blocks, meta = [], [], {}
    i = 0
    if lines and lines[0].strip() == "---":
        end = next((j for j in range(1, len(lines)) if lines[j].strip() in ("---", "...")), None)
        if end is not None:
            meta = _parse_front_matter([(j + 1, lines[j]) for j in range(1, end)], name, warnings)
            i = end + 1

    pending, pending_line = [], i + 1

    def flush():
        nonlocal pending
        if pending:
            blocks.append(Markdown("".join(pending), pending_line))
            pending = []

    while i < len(lines):
        line = lines[i]
        match = FENCE_RE.match(line)
        if not match:
            if not pending:
                pending_line = i + 1
            _scan_syntax(line, i + 1, name, warnings)
            pending.append(line + "\n")
            i += 1
            continue
        indent, fence, info = match.groups()
        char, length = fence[0], len(fence)
        end = next((j for j in range(i + 1, len(lines)) if _closes(lines[j], char, length)), None)
        chunk_info = CHUNK_INFO_RE.match(info)
        escaped = ESCAPED_INFO_RE.match(info)
        if chunk_info and char == "`":
            if end is None:
                raise RenderError(f"{name}:{i + 1}: code chunk is never closed", i + 1)
            engine = chunk_info.group(1)
            body = lines[i + 1 : end]
            if engine != "python":
                warnings.append(UNSUPPORTED.format(file=name, line=i + 1, feature=f"the {engine} engine"))
            else:
                flush()
                options, where, k = {}, [], 0
                while k < len(body) and body[k].startswith("#|"):
                    match = OPTION_RE.match(body[k])
                    if not match:
                        feature = "this chunk option line"
                        warnings.append(UNSUPPORTED.format(file=name, line=i + 2 + k, feature=feature))
                        k += 1
                        continue
                    key, value = match.groups()
                    where.append((key, i + 2 + k))
                    k += 1
                    if _strip_comment(value).strip() == "":
                        items = []
                        while k < len(body) and LIST_ITEM_RE.match(body[k]):
                            items.append(parse_scalar(LIST_ITEM_RE.match(body[k]).group(1)))
                            k += 1
                        options[key] = items or None
                    else:
                        options[key] = parse_scalar(value)
                _check_options(options, where, name, warnings)
                options = {key: value for key, value in options.items() if key in CHUNK_OPTIONS}
                code = "".join(row + "\n" for row in body[k:])
                blocks.append(Chunk(engine, options, code, i + 1))
            i = end + 1
            pending_line = i + 1
            continue
        if end is None and escaped and char == "`":
            raise RenderError(f"{name}:{i + 1}: code chunk is never closed", i + 1)
        if end is None:
            end = len(lines) - 1
        body = lines[i + 1 : end]
        if not pending:
            pending_line = i + 1
        if escaped and char == "`":
            inner = [f"```{{{escaped.group(1)}}}", *body, "```"]
            longest = max((len(run) for row in inner for run in re.findall(r"`+", row)), default=0)
            outer = "`" * max(3, longest + 1)
            pending.append(f"{outer}markdown\n" + "".join(row + "\n" for row in inner) + f"{outer}\n")
        else:
            for k, row in enumerate(body):
                inner_match = FENCE_RE.match(row)
                if inner_match and CHUNK_INFO_RE.match(inner_match.group(3)):
                    engine = CHUNK_INFO_RE.match(inner_match.group(3)).group(1)
                    warnings.append(
                        UNSUPPORTED.format(
                            file=name, line=i + 2 + k, feature=f"a {engine} chunk inside another code fence"
                        )
                    )
            pending.append("".join(row + "\n" for row in lines[i : end + 1]))
        i = end + 1
    flush()
    return Document(meta, blocks, warnings)


SMART_RE = re.compile(r"[\"']|\.\.\.|--")
TABLE_RULE_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
THEMATIC_BREAK_RE = re.compile(r"^ {0,3}([-*_])(\s*\1){2,}\s*$")
SMART_FEATURE = "smart punctuation (add from: markdown-smart to keep text as written)"


TAG_RE = re.compile(r"</?[A-Za-z][^<>]*>")
LIST_ITEM_START_RE = re.compile(r"^ {0,3}([-*+]|[0-9]{1,9}[.)])(\s|$)")


def _prose_lines(markdown: str):
    """(offset, line, previous line) for each line outside fenced and indented code blocks.

    An indented line opens a code block only after a blank line and outside a list; inside a
    list it is the item's own paragraph, and after a paragraph line it continues it.
    """
    fence, previous, in_list, in_code = None, "", False, False
    for offset, line in enumerate(markdown.splitlines()):
        match = FENCE_RE.match(line)
        if fence:
            if match and match.group(2)[0] == fence[0] and len(match.group(2)) >= len(fence) and not match.group(3):
                fence = None
            previous = ""
            continue
        if match:
            fence, previous, in_code = match.group(2), "", False
            continue
        indented = line.startswith(("    ", "\t"))
        if not line.strip():
            previous = line
            continue
        if in_code and indented:
            continue
        in_code = False
        if LIST_ITEM_START_RE.match(line):
            in_list = True
        elif not indented and not line.startswith(" "):
            in_list = False
        if indented and not in_list and not previous.strip():
            in_code = True
            continue
        yield offset, line, previous
        previous = line


def _prose_text(line: str) -> str:
    """The line without code spans and HTML tags, which pandoc's reader leaves as they are."""
    return TAG_RE.sub("", CODE_SPAN_RE.sub("", line))


def _has_smart_punctuation(markdown: str) -> bool:
    """Whether Quarto's default reader would turn any of this text into typographic punctuation."""
    for _, line, _ in _prose_lines(markdown):
        if TABLE_RULE_RE.match(line) or THEMATIC_BREAK_RE.match(line):
            continue
        if SMART_RE.search(_prose_text(line)):
            return True
    return False


def _is_parameters(options: dict) -> bool:
    """Whether a chunk is tagged parameters: a tags list holding it, or tags: parameters."""
    tags = options.get("tags")
    return tags == "parameters" or (isinstance(tags, list) and "parameters" in tags)


DEFAULT_OPTIONS = {"echo": True, "eval": True, "output": True, "include": True}
INLINE_RE = re.compile(r"`\{python\}\s+([^`]+?)`")


class ParameterError(RenderError):
    """-P values the document cannot take."""


class StrictError(Exception):
    """Raised by render(strict=True) after a render that issued warnings."""

    def __init__(self, warnings: list):
        super().__init__(f"{len(warnings)} warning(s) under --strict")
        self.warnings = warnings


def parse_param(text: str) -> tuple:
    """`key:value` as quarto render -P takes it; the value is read as a YAML scalar."""
    key, sep, value = text.partition(":")
    if not sep or not key.strip():
        raise ValueError(f"parameter {text!r} is not key:value")
    return key.strip(), parse_scalar(value)


def _fenced(text: str, info: str = "") -> str:
    """A code block for text, with a fence longer than any backtick run inside it."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    body = text if text.endswith("\n") else text + "\n"
    return f"{fence}{' ' + info if info else ''}\n{body}{fence}"


def _ends_with_semicolon(code: str, node: ast.AST) -> bool:
    """Whether the source after node starts with `;`, which Jupyter takes as "show no value"."""
    lines = code.splitlines()
    rest = lines[node.end_lineno - 1][node.end_col_offset :] + "\n" + "\n".join(lines[node.end_lineno :])
    rest = "\n".join(line.split("#", 1)[0] for line in rest.splitlines())
    return rest.strip().startswith(";")


def _run(code: str, namespace: dict, filename: str) -> tuple:
    """Run code as a Jupyter cell: (printed text, stderr text, value of a trailing expression or None)."""
    tree = ast.parse(code, filename)
    tail = None
    if tree.body and isinstance(tree.body[-1], ast.Expr) and not _ends_with_semicolon(code, tree.body[-1]):
        tail = ast.Expression(tree.body.pop().value)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), pywarnings.catch_warnings():
        # Jupyter prints warnings to the cell's stderr; do the same whoever else is listening.
        pywarnings.showwarning = lambda message, category, filename, lineno, file=None, line=None: err.write(
            pywarnings.formatwarning(message, category, filename, lineno, line)
        )
        exec(compile(tree, filename, "exec"), namespace)
        value = eval(compile(tail, filename, "eval"), namespace) if tail else None
    return out.getvalue(), err.getvalue(), value


RICH_METHODS = (
    "_repr_html_", "_repr_markdown_", "_repr_latex_", "_repr_png_", "_repr_jpeg_", "_repr_svg_",
    "_repr_json_", "_repr_mimebundle_", "_ipython_display_",
)
PRETTY_WIDTH = 79


def _display_problem(value) -> str | None:
    """Why Jupyter would show value differently from repr(), or None."""
    if any(hasattr(type(value), name) for name in RICH_METHODS):
        return "rich display (a value with _repr_*_ methods)"
    if isinstance(value, (set, frozenset)) and len(value) > 1:
        return "a value IPython prints differently (print it instead)"
    if isinstance(value, (list, tuple, dict, set, frozenset)) and len(repr(value)) > PRETTY_WIDTH:
        return "a value IPython prints differently (print it instead)"
    return None


SUBSUP_RE = re.compile(r"(?<![~\\])~[^~\s]+~(?!~)|(?<!\\)\^[^\^\s]+\^")
CITATION_RE = re.compile(r"\[[^\]\n]*(?<![\w.@])@[A-Za-z_]")
SPAN_RE = re.compile(r"\]\{")
LIST_OR_HEADING_RE = re.compile(r"^ {0,3}([-*+]|[0-9]{1,9}[.)])\s+\S|^ {0,3}#{1,6}(\s|$)")
BLOCK_START_RE = re.compile(r"^\s|^([-*+]|[0-9]{1,9}[.)])\s|^#|^[|>]|^<")
LIST_AFTER_PARAGRAPH = "a list or heading right after a paragraph line (add a blank line)"


def _pandoc_differences(markdown: str) -> list:
    """(line offset, feature) for markdown that pandoc's reader takes differently from GFM."""
    found = []
    for offset, line, previous in _prose_lines(markdown):
        if (
            LIST_OR_HEADING_RE.match(line)
            and previous.strip()
            and not BLOCK_START_RE.match(previous)
            and not TABLE_RULE_RE.match(previous)
        ):
            found.append((offset, LIST_AFTER_PARAGRAPH))
        bare = _prose_text(line)
        if SUBSUP_RE.search(bare):
            found.append((offset, "pandoc subscript or superscript"))
        if CITATION_RE.search(bare):
            found.append((offset, "citation"))
        if SPAN_RE.search(bare):
            found.append((offset, "bracketed span"))
    return found


def _inline(text: str, first_line: int, namespace: dict, file: str, notes: list) -> str:
    """Replace `{python} expr` in markdown text, outside code fences, with str(value)."""
    out, fence = [], None
    for offset, line in enumerate(text.splitlines(keepends=True)):
        match = FENCE_RE.match(line.rstrip("\n"))
        if fence:
            if match and match.group(2)[0] == fence[0] and len(match.group(2)) >= len(fence) and not match.group(3):
                fence = None
            out.append(line)
            continue
        if match:
            fence = match.group(2)
            out.append(line)
            continue

        def evaluate(found, number=first_line + offset):
            try:
                value = eval(found.group(1), namespace)
            except (Exception, SystemExit) as error:
                raise RenderError(f"{file}:{number}: inline expression {found.group(1)!r} raised {error!r}", number)
            shown = repr(value)[1:-1] if isinstance(value, str) else repr(value)
            if shown != str(value):
                feature = "an inline value Quarto shows differently (escape characters or a repr)"
                notes.append(UNSUPPORTED.format(file=file, line=number, feature=feature))
            return str(value)

        out.append(INLINE_RE.sub(evaluate, line))
    return "".join(out)


def render(path, params: dict | None = None, strict: bool = False, warn: Callable | None = None) -> str:
    """Render the .qmd at path to markdown and return it."""
    path = Path(path)
    file = str(path)
    warn = warn or (lambda message: print(message, file=sys.stderr))
    doc = parse_document(path.read_text(encoding="utf-8-sig"), file)
    for message in doc.warnings:
        warn(message)
    if strict and doc.warnings:
        raise StrictError(list(doc.warnings))
    defaults = {**DEFAULT_OPTIONS, **doc.meta.get("execute", {})}
    has_parameters = any(isinstance(b, Chunk) and _is_parameters(b.options) for b in doc.blocks)
    if params and not has_parameters:
        raise ParameterError("parameters given but the document has no chunk tagged parameters")

    def note(line, feature):
        message = UNSUPPORTED.format(file=file, line=line, feature=feature)
        doc.warnings.append(message)
        warn(message)

    def check_markdown(text, line_of):
        for offset, feature in _pandoc_differences(text):
            note(line_of(offset), feature)

    pieces = []
    title = doc.meta.get("title")
    if title is not None and doc.meta.get("from") == "markdown-smart" and _has_smart_punctuation(str(title)):
        note(1, SMART_FEATURE)
    if doc.meta.get("title") is not None:
        pieces.append(f"# {doc.meta['title']}")
    namespace = {"__name__": "__main__"}
    folder = str(path.resolve().parent)
    saved_cwd, saved_path, saved_modules = os.getcwd(), list(sys.path), set(sys.modules)
    try:
        os.chdir(folder)
        sys.path.insert(0, folder)
        for block in doc.blocks:
            if isinstance(block, Markdown):
                inline_notes = []
                text = _inline(block.text, block.line, namespace, file, inline_notes)
                for message in inline_notes:
                    doc.warnings.append(message)
                    warn(message)
                check_markdown(text, lambda offset, start=block.line: start + offset)
                pieces.append(text)
                continue
            options = {**defaults, **block.options}
            shown = []
            if options["echo"]:
                shown.append(_fenced(block.code, "python"))
            if options["eval"]:
                try:
                    printed, errors, value = _run(block.code, namespace, f"<chunk at {file}:{block.line}>")
                except (Exception, SystemExit):
                    raise RenderError(
                        f"{file}:{block.line}: chunk raised an error\n{traceback.format_exc()}", block.line
                    ) from None
                if _is_parameters(block.options) and params:
                    namespace.update(params)
                if options["output"] and options["include"]:
                    if errors:
                        note(block.line, "output to stderr (warnings, logging)")
                    problem = _display_problem(value) if value is not None else None
                    if problem:
                        note(block.line, problem)
                if options["output"] == "asis":
                    if printed.strip():
                        if options["include"]:
                            check_markdown(printed, lambda offset, start=block.line: start)
                        shown.append(printed)
                    if value is not None:
                        shown.append(_fenced(repr(value)))
                elif options["output"]:
                    # Quarto writes printed text and a trailing value as two indented blocks with
                    # only a blank line between, which markdown reads as one block.
                    printed = printed.lstrip("\n") if printed.strip() else ""
                    parts = [printed.rstrip("\n"), repr(value) if value is not None else ""]
                    text = "\n\n".join(part for part in parts if part)
                    if text:
                        shown.append(_fenced(text))
            if options["include"]:
                pieces += shown
    finally:
        os.chdir(saved_cwd)
        sys.path[:] = saved_path
        for name in set(sys.modules) - saved_modules:
            origin = getattr(sys.modules[name], "__file__", None) or ""
            if origin and os.path.abspath(origin).startswith(folder + os.sep):
                del sys.modules[name]

    parts = [piece.strip("\n") for piece in pieces]
    result = "\n\n".join(part for part in parts if part.strip()) + "\n"
    if doc.meta.get("from") != "markdown-smart" and _has_smart_punctuation(result):
        message = UNSUPPORTED.format(file=file, line=1, feature=SMART_FEATURE)
        doc.warnings.append(message)
        warn(message)
    if strict and doc.warnings:
        raise StrictError(list(doc.warnings))
    return result


def main(argv: list | None = None) -> int:
    """Command line: python miniqmd.py render DOC.qmd [-o OUT.md | -o -] [-P key:value ...] [--strict]"""
    import argparse

    parser = argparse.ArgumentParser(prog="miniqmd", description="Render a subset of Quarto .qmd to markdown.")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("render", help="render a .qmd to markdown")
    command.add_argument("input", help="the .qmd document")
    command.add_argument("-o", "--output", help="output file; - for stdout (default: the input with .md)")
    command.add_argument("-P", dest="params", action="append", default=[], metavar="KEY:VALUE", help="a parameter")
    command.add_argument("--strict", action="store_true", help="fail if anything is unsupported")
    try:
        args = parser.parse_args(argv)
        params = dict(parse_param(item) for item in args.params)
    except SystemExit as exit:
        return 0 if exit.code == 0 else 2
    except ValueError as error:
        print(f"miniqmd: {error}", file=sys.stderr)
        return 2
    source = Path(args.input)
    if not source.is_file():
        print(f"miniqmd: no such file: {source}", file=sys.stderr)
        return 2
    target = None if args.output == "-" else Path(args.output) if args.output else source.with_suffix(".md")
    if target is not None and target.resolve() == source.resolve():
        print(f"miniqmd: refusing to overwrite the input {source}; pass -o", file=sys.stderr)
        return 2
    try:
        markdown = render(source, params=params or None, strict=args.strict)
    except ParameterError as error:
        print(f"miniqmd: {error}", file=sys.stderr)
        return 2
    except RenderError as error:
        print(f"miniqmd: {error}", file=sys.stderr)
        return 1
    except StrictError as error:
        print(f"miniqmd: {error}", file=sys.stderr)
        return 1
    if target is None:
        stream = getattr(sys.stdout, "buffer", None)
        if stream is None:
            sys.stdout.write(markdown)
        else:
            sys.stdout.flush()
            stream.write(markdown.encode("utf-8"))
            stream.flush()
    else:
        target.write_text(markdown, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
