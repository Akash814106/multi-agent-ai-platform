import chromadb
from uuid import uuid4
from time import time
from backend.memory.policy import filter_matches

client = chromadb.PersistentClient(path="./chroma_db")

collection = client.get_or_create_collection(
    name="user_memory"
)


def save_memory(
    memory_text,
    user_email,
):

    collection.add(
        documents=[memory_text],
        metadatas=[
            {
                "user_email": user_email,
                "created_at": time(),
            }
        ],
        ids=[uuid4().hex]
    )


def retrieve_memory(
    query,
    user_email,
):

    results = collection.query(
        query_texts=[query],
        n_results=6,
        where={
            "user_email": user_email
        },
        include=["documents", "metadatas", "distances"],
    )
    configuration = collection.configuration
    index = configuration.get("hnsw") or configuration.get("spann") or {}
    metric = index.get("space") or (collection.metadata or {}).get("hnsw:space", "l2")
    return filter_matches(query, user_email, results, metric)
