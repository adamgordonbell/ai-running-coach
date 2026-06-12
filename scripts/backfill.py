"""One-off: load existing running history into Pinecone memory.

Reads prompts/athlete_context.md (one observation per bullet, grouped under
## section headers) and upserts each bullet as a record. The section name rides
along as metadata so you can see where a recalled note came from.

Point SOURCE at a different file to backfill your real running journal — any
markdown with `- ` bullets works; each bullet becomes one record. See
prompts/running-history.example.md for the journal format; copy it to
prompts/running-history.md (gitignored, like .env) and point BACKFILL_SOURCE
at it:

    uv run --with pinecone python scripts/backfill.py
    BACKFILL_SOURCE=prompts/running-history.md uv run --with pinecone python scripts/backfill.py
"""
import os
import sys

# Allow `from app import memory` when run from the repo root.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import memory  # noqa: E402

SOURCE = os.environ.get("BACKFILL_SOURCE", "prompts/athlete_context.md")


def parse_bullets(path: str) -> list[tuple[str, str]]:
    """Return (section, text) for every `- ` bullet under a `## ` header."""
    section = "general"
    out = []
    for line in open(path):
        line = line.rstrip()
        if line.startswith("## "):
            section = line[3:].strip().lower()
        elif line.startswith("- "):
            out.append((section, line[2:].strip()))
    return out


def main() -> None:
    bullets = parse_bullets(SOURCE)
    print(f"Backfilling {len(bullets)} notes from {SOURCE} ...")
    for section, text in bullets:
        memory.remember(text, source=f"backfill:{section}")
    print(f"Done. Upserted {len(bullets)} records into namespace '{memory.NAMESPACE}'.")


if __name__ == "__main__":
    main()
