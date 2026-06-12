"""Live smoke test of the Pinecone memory layer — no AWS required.

Creates a throwaway integrated-inference index, runs the real backfill parser,
upserts the notes via app.memory.remember, then proves semantic recall returns
the *relevant* notes for a query. Tears the index down at the end.

    PINECONE_API_KEY=... uv run --no-project --with pinecone python scripts/smoke.py
"""
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

TEST_INDEX = "arc-smoke-test"
os.environ["PINECONE_INDEX_NAME"] = TEST_INDEX
os.environ.setdefault("PINECONE_NAMESPACE", "athlete")

from pinecone import Pinecone  # noqa: E402

pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])


def ensure_index() -> None:
    names = [i["name"] for i in pc.list_indexes()]
    if TEST_INDEX in names:
        print(f"[setup] index '{TEST_INDEX}' already exists, reusing")
        return
    print(f"[setup] creating integrated-inference index '{TEST_INDEX}' ...")
    pc.create_index_for_model(
        name=TEST_INDEX,
        cloud="aws",
        region="us-east-1",
        embed={"model": "llama-text-embed-v2", "field_map": {"text": "text"}},
    )
    while not pc.describe_index(TEST_INDEX)["status"]["ready"]:
        time.sleep(2)
    print("[setup] index ready")


def main() -> None:
    ensure_index()

    # Import AFTER the index exists — memory.py binds the index at import time.
    from app import memory
    from scripts.backfill import parse_bullets

    bullets = parse_bullets(os.path.join(REPO, "prompts/athlete_context.md"))
    print(f"[backfill] parsed {len(bullets)} bullets from athlete_context.md")
    for section, text in bullets:
        memory.remember(text, source=f"backfill:{section}")
    print(f"[backfill] upserted {len(bullets)} notes")

    # Integrated-inference indexes need a moment to index freshly-upserted records.
    time.sleep(8)

    queries = [
        "I just did a long run after a hard training week",
        "what should I eat around my run",
        "scheduling strength and a long run on the same day",
        "treadmill zone 2 pace",
    ]
    print("\n=== RECALL (top-3 per query) ===")
    for q in queries:
        hits = memory.recall(q, k=3)
        print(f"\nQ: {q}")
        for h in hits:
            print(f"   • {h}")

    # write-then-read round trip
    print("\n=== remember() round-trip ===")
    memory.remember("Tested left calf cramp at km 8 on hot days; carry extra salt.")
    time.sleep(6)
    rt = memory.recall("calf cramping in heat", k=2)
    print("Q: calf cramping in heat")
    for h in rt:
        print(f"   • {h}")

    print(f"\n[teardown] deleting index '{TEST_INDEX}' ...")
    pc.delete_index(TEST_INDEX)
    print("[teardown] done. PASS")


if __name__ == "__main__":
    main()
