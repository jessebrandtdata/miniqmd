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


import re
from dataclasses import dataclass, field

UNSUPPORTED = "{file}:{line}: {feature} is not supported; use quarto render for full features"
FRONT_MATTER_KEYS = {"title", "format", "jupyter", "execute"}
CHUNK_OPTIONS = {"echo", "eval", "output", "include", "tags"}
FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})\s*(.*?)\s*$")
CHUNK_INFO_RE = re.compile(r"^\{([A-Za-z0-9_]+)(?:[\s,][^}]*)?\}$")
ESCAPED_INFO_RE = re.compile(r"^\{\{([A-Za-z0-9_]+)(?:[\s,][^}]*)?\}\}$")
OPTION_RE = re.compile(r"^#\|\s*([\w-]+)\s*:\s*(.*?)\s*$")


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


def parse_scalar(text: str):
    """Read a YAML scalar the way Quarto reads -P values and simple front matter."""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        return text[1:-1]
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if text in ("null", "Null", "NULL", "~", ""):
        return None
    if text.startswith("[") and text.endswith("]"):
        return [parse_scalar(item) for item in text[1:-1].split(",") if item.strip()]
    for kind in (int, float):
        try:
            return kind(text)
        except ValueError:
            pass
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
                while k < len(body) and OPTION_RE.match(body[k]):
                    key, value = OPTION_RE.match(body[k]).groups()
                    options[key] = parse_scalar(value)
                    where.append((key, i + 2 + k))
                    k += 1
                _check_options(options, where, name, warnings)
                options = {key: value for key, value in options.items() if key in CHUNK_OPTIONS}
                code = "".join(row + "\n" for row in body[k:])
                blocks.append(Chunk(engine, options, code, i + 1))
            i = end + 1
            pending_line = i + 1
            continue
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
