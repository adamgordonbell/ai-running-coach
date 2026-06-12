"""Validate that vector search earns its place: surface the ONE relevant note
buried in hundreds, when the query shares no keywords with it — and show the
coach grounding real advice on what it retrieved.

    PINECONE_API_KEY=... OPENAI_API_KEY=... \
      uv run --no-project --with pinecone --with typing_extensions --with openai \
      python scripts/validate_search.py
"""
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

INDEX = "arc-validate"
os.environ["PINECONE_INDEX_NAME"] = INDEX
os.environ.setdefault("PINECONE_NAMESPACE", "athlete")

from pinecone import Pinecone  # noqa: E402

pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])

# --- Needles: distinctive, hard-won lessons. Note the wording. ---
NEEDLES = [
    "2024-09-14: Ran the Sunday long run the day after Thursday's hard hill repeats. "
    "Left calf seized up at km 18 and I lost 5 days completely. Rule learned: never put a "
    "long run within 48 hours of a hard interval session.",
    "2025-01-22: Bonked badly around km 25 of the marathon-pace workout — I'd taken no fuel "
    "at all. New rule: one gel every 35 minutes on anything longer than 90 minutes.",
    "2025-03-03: Moved to the wide-toe-box trail shoes after the bruised metatarsal from rocky "
    "descents. Zero forefoot pain since, even on technical terrain.",
    "2025-05-10: Found that queuing up a three-film watchlist before a treadmill long run "
    "completely kills the boredom — by far my best adherence trick.",
    "2024-12-08: Two espressos before the cold-morning tempo and my heart rate ran 8-10 bpm "
    "high all session, pace felt wrong. Caffeine + cold = skewed HR. Cut the second cup.",
]

# Each query is phrased so it shares essentially NO keywords with its needle —
# a keyword/grep search would miss it. (expected_substring proves the right hit.)
PROBES = [
    ("I smashed a hill-sprint session Tuesday and I'm tempted to do a 20k this weekend — risky?",
     "within 48 hours"),
    ("what's my eating rule for runs over an hour and a half?",
     "every 35 minutes"),
    ("my toes ache going downhill on rocky trails — did anything fix that?",
     "wide-toe-box"),
    ("how do I stop getting bored on the treadmill for two hours straight?",
     "three-film watchlist"),
    ("why does my pulse read so high when I run on freezing mornings after coffee?",
     "Caffeine + cold"),
]


# Realistic journal-style observations — the kind of note that actually belongs
# in long-term memory (raw metric rows live in DynamoDB in the real app). These
# are genuine in-domain distractors: same vocabulary world as the needles.
OBS = [
    "Legs felt heavy for the first 20 minutes then opened up — typical after a desk-heavy day.",
    "Slept badly, run felt like wading through mud, cut it short and didn't force it.",
    "New route along the river is flat and fast, good for tempo days.",
    "Wore the road shoes on gravel by mistake, fine but a bit slippy on the loose stuff.",
    "Sunny and 14C, perfect long-run weather, kept it conversational the whole way.",
    "Tried negative splits today, second half a minute quicker, felt controlled.",
    "Right hamstring a little tight after sitting on a long flight, eased off after a mile.",
    "Ran with the club, ended up way too fast in zone 4 the whole time as usual.",
    "Cold wind off the lake, hands went numb, need better gloves before December.",
    "Listened to a history podcast, time flew, easy 70 minutes done.",
    "Felt a niggle behind the right knee on the downhill section, walked it out.",
    "Morning run before the kids woke up — quiet streets, best part of the day.",
    "Tested the new hydration vest, sloshed a bit until I cinched the straps.",
    "Big work deadline, skipped the planned session and did 20 minutes easy instead.",
    "Track was busy so I did the intervals on the bike path, paces a touch slower.",
    "Ate too close to the start, stomach complained for the first couple of km.",
    "Rain the whole way but honestly one of my favourite runs in ages.",
    "Hill day — legs cooked by rep six, called it there rather than grinding junk.",
    "Felt unstoppable today, probably the taper, banked an easy long one.",
    "Forgot to charge the watch, ran by feel, weirdly liberating.",
]


def make_haystack(n: int = 150) -> list[dict]:
    """n realistic journal observations — in-domain distractors the needle must beat."""
    recs = []
    for i in range(n):
        base = OBS[i % len(OBS)]
        mo = 1 + (i % 12)
        day = 1 + (i % 27)
        recs.append({
            "id": f"obs-{i}",
            "text": f"2025-{mo:02d}-{day:02d}: {base}",
            "source": "observation",
        })
    return recs


def recall_reranked(idx, ns, query: str, k: int = 3, pool: int = 30) -> list[str]:
    """Cascading retrieval: dense top-`pool`, then hosted rerank to top-`k`."""
    res = idx.search(
        namespace=ns, query={"inputs": {"text": query}, "top_k": pool},
        rerank={"model": "bge-reranker-v2-m3", "rank_fields": ["text"], "top_n": k},
    )
    return [h["fields"]["text"] for h in res["result"]["hits"]]


def ensure_index():
    if INDEX in pc.list_indexes().names():
        print(f"[setup] reusing index '{INDEX}'")
        return
    print(f"[setup] creating index '{INDEX}' ...")
    pc.create_index_for_model(
        name=INDEX, cloud="aws", region="us-east-1",
        embed={"model": "llama-text-embed-v2", "field_map": {"text": "text"}},
    )
    while not pc.describe_index(INDEX)["status"]["ready"]:
        time.sleep(2)


def main():
    ensure_index()
    from app import memory

    haystack = make_haystack(150)
    needles = [{"id": f"needle-{i}", "text": t, "source": "lesson"}
               for i, t in enumerate(NEEDLES)]
    all_recs = haystack + needles
    print(f"[load] upserting {len(all_recs)} notes ({len(haystack)} journal observations + {len(needles)} planted lessons)")
    idx = pc.Index(INDEX)
    for j in range(0, len(all_recs), 90):
        idx.upsert_records(namespace=memory.NAMESPACE, records=all_recs[j:j + 90])
    time.sleep(10)

    # ---- Demo A: semantic precision, dense vs reranked (no shared keywords) ----
    print("\n" + "=" * 70)
    print("DEMO A — paraphrased query finds the buried lesson (no keyword overlap)")
    print("=" * 70)
    dense_hits = rerank_hits = 0
    for q, expect in PROBES:
        dense = memory.recall(q, k=3)
        rerk = recall_reranked(idx, memory.NAMESPACE, q, k=3)
        dr = next((r + 1 for r, n in enumerate(dense) if expect.lower() in n.lower()), None)
        rr = next((r + 1 for r, n in enumerate(rerk) if expect.lower() in n.lower()), None)
        dense_hits += dr == 1
        rerank_hits += rr == 1
        print(f"\nQ: {q}")
        print(f"   dense top-3 rank: {dr or '—'}   |   reranked top-3 rank: {rr or '—'}")
        print(f"   reranked #1: {rerk[0][:120]}")
    print(f"\n[Demo A] top-1 hit rate — dense: {dense_hits}/{len(PROBES)}   reranked: {rerank_hits}/{len(PROBES)}")

    # ---- Demo B: the coach grounds advice on what it retrieved ----
    print("\n" + "=" * 70)
    print("DEMO B — coach response WITH memory vs WITHOUT (same situation)")
    print("=" * 70)
    from app import llm
    situation = ("Today is Saturday. Adam did a hard hill-repeat workout on Thursday and is "
                 "planning a 20 km long run tomorrow (Sunday). Write his coaching note.")

    print("\n--- WITHOUT memory (retrieval disabled) ---")
    _orig = memory.recall
    memory.recall = lambda *a, **k: []
    try:
        print(llm.chat(situation).strip())
    finally:
        memory.recall = _orig

    print("\n--- WITH Pinecone memory ---")
    print(llm.chat(situation).strip())

    print(f"\n[teardown] deleting index '{INDEX}'")
    pc.delete_index(INDEX)
    print("[teardown] done.")


if __name__ == "__main__":
    main()
