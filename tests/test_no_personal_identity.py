"""No person's name is hardcoded in this repo.

House rule: source and docs name positions (user, maintainer), never a person.
This test greps every tracked text file for the maintainer's name tokens. The
tokens are assembled from pieces so this file does not match itself, and this
file is skipped anyway. Run it after `git add`: untracked files are invisible
to `git ls-files`.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN_RE = re.compile("|".join(["jes" + "se", "bran" + "dt"]), re.IGNORECASE)
# Strings that contain a token but name an account, not a person.
ALLOWED_TOKENS = ("jessebrandtdata",)
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", ".superpowers"}


def tracked_files():
    if shutil.which("git") and (ROOT / ".git").exists():
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True)
        return [ROOT / line for line in out.stdout.splitlines()]
    found = []
    for directory, subdirs, files in os.walk(ROOT, onerror=lambda error: None):
        subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
        found += [Path(directory) / name for name in files]
    return found


def test_no_name_in_source():
    hits = []
    for path in tracked_files():
        if path.resolve() == Path(__file__).resolve() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, PermissionError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            cleaned = line
            for allowed in ALLOWED_TOKENS:
                cleaned = cleaned.replace(allowed, "")
            if TOKEN_RE.search(cleaned):
                hits.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert not hits, "name found:\n" + "\n".join(hits)
