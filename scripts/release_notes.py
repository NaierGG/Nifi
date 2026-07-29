"""Create a release-note preface from the top changelog section."""

from __future__ import annotations

import argparse
from pathlib import Path

MAX_NOTES_CHARACTERS = 20_000


def current_changelog(path: Path) -> str:
    """Return the first released version section without interpreting Markdown."""

    lines = path.read_text(encoding="utf-8").splitlines()
    collected: list[str] = []
    started = False
    for line in lines:
        if line.startswith("## "):
            if started:
                break
            if line.strip() == "## [Unreleased]":
                continue
            started = True
        if started:
            collected.append(line)
    content = "\n".join(collected).strip()
    return content[:MAX_NOTES_CHARACTERS]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    notes = current_changelog(Path("CHANGELOG.md"))
    arguments.output.write_text(
        notes
        + (
            "\n\nGitHub-generated notes below include merged pull-request "
            "and contributor metadata.\n"
        ),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
