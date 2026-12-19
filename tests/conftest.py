import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import re

SAMPLES = Path(__file__).resolve().parent / "samples"
EXPECTED = Path(__file__).resolve().parent / "expected"
SAMPLE_NAMES = sorted(path.stem for path in SAMPLES.glob("*.qmd"))


def sample_params(name):
    from miniqmd import parse_param

    args = SAMPLES / f"{name}.args"
    return dict(parse_param(line) for line in args.read_text().split()) if args.exists() else None


def normalize_text(markdown):
    """Fallback comparison when Quarto is absent: the differences pandoc's gfm writer makes.

    Joins wrapped prose lines, strips table padding, turns indented code blocks into
    fenced ones, drops empty HTML comments, and collapses blank lines.
    """
    blocks, current = [], []
    lines = markdown.replace("\r\n", "\n").split("\n")
    i = 0
    out = []
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("    ") or (line == "" and out and out[-1].startswith("    ") and i + 1 < len(lines) and lines[i + 1].startswith("    ")):
            block = []
            while i < len(lines) and (lines[i].startswith("    ") or (lines[i].strip() == "" and i + 1 < len(lines) and lines[i + 1].startswith("    ") and block)):
                block.append(lines[i][4:].rstrip())
                i += 1
            out += ["```", *block, "```"]
            continue
        if line.startswith("```"):
            out.append(line.split()[0] if line.strip("`") == "" else "```" + line.strip("` "))
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                out.append(lines[i].rstrip())
                i += 1
            if i < len(lines):
                out.append("```")
            i += 1
            continue
        if line == "<!-- -->":
            i += 1
            continue
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            cells = [re.sub(r"^:?-+:?$", lambda m: ("---:" if m.group().endswith(":") else "---"), cell) for cell in cells]
            out.append("| " + " | ".join(cells) + " |")
            i += 1
            continue
        if out and line and out[-1] and not out[-1].startswith(("|", "```", "#", "- ")) and not line.startswith(("#", "- ", "|")):
            out[-1] += " " + line.strip()
        else:
            out.append(line)
        i += 1
    text = "\n".join(out)
    return re.sub(r"\n{2,}", "\n\n", text).strip()
