"""Create the Pinecone integrated-inference index if it doesn't exist.

For LOCAL dev only — in production Pulumi owns the index. Lets you run the
coach CLI end-to-end without deploying any AWS infra.

    PINECONE_INDEX_NAME=ai-running-coach-local \
      uv run --no-project --with pinecone --with typing_extensions python scripts/ensure_index.py
"""
import os
import time

from pinecone import Pinecone

name = os.environ["PINECONE_INDEX_NAME"]
pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])

if name in pc.list_indexes().names():
    print(f"index '{name}' already exists")
else:
    print(f"creating integrated-inference index '{name}' ...")
    pc.create_index_for_model(
        name=name, cloud="aws", region="us-east-1",
        embed={"model": "llama-text-embed-v2", "field_map": {"text": "text"}},
    )
    while not pc.describe_index(name)["status"]["ready"]:
        time.sleep(2)
    print("ready")
