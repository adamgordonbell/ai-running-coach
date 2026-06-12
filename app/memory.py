"""Long-term memory backed by Pinecone integrated inference.

This replaces the S3 append-the-whole-file mechanism. Two operations:

- remember(text):  embed + upsert one observation   (was: append a bullet to S3)
- recall(query):   embed + top-k semantic retrieval  (was: dump the entire file)

"Integrated inference" means Pinecone embeds the text server-side — we send raw
strings, never vectors, so there's no separate embedding pipeline to run.
"""
import os
from uuid import uuid4

from pinecone import Pinecone

INDEX_NAME = os.environ["PINECONE_INDEX_NAME"]
NAMESPACE = os.environ.get("PINECONE_NAMESPACE", "athlete")

_pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
_index = _pc.Index(INDEX_NAME)


def remember(text: str, source: str = "observation", **fields) -> None:
    """Upsert one durable note. Pinecone embeds `text` on the way in."""
    _index.upsert_records(
        namespace=NAMESPACE,
        records=[{"id": str(uuid4()), "text": text, "source": source, **fields}],
    )


def recall(query: str, k: int = 8) -> list[str]:
    """Return the k most relevant notes for the current situation."""
    res = _index.search(namespace=NAMESPACE, top_k=k, inputs={"text": query})
    return [hit["fields"]["text"] for hit in res["result"]["hits"]]
