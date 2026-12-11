"""Local RAG store: city guides in a persistent ChromaDB collection.

Embeddings use Chroma's built-in all-MiniLM-L6-v2 (ONNX, runs locally, no API key).
Each entry is one document with metadata {city, category, name, area, budget}, so the
advisor can filter by city and interest category before semantic ranking.

Build / rebuild:  .venv/bin/python -m travel.rag
"""

import json
import sys

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from travel.config import ROOT

DB_PATH = ROOT / ".chroma"
DATA_PATH = ROOT / "travel" / "data" / "city_guides.json"
COLLECTION = "city_guides"
CATEGORIES = ["Wellness", "Food", "Activities", "Culture", "Nightlife", "Outdoors"]

_collection = None


def get_collection():
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(path=str(DB_PATH))
        _collection = client.get_or_create_collection(
            COLLECTION,
            embedding_function=DefaultEmbeddingFunction(),
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


def _doc_text(e: dict) -> str:
    tags = ", ".join(e.get("tags", []))
    return f"{e['name']} ({e['category']}, {e['area']}, {e['city']}). {e['description']} Tags: {tags}."


def build_index(reset: bool = True) -> int:
    entries = json.loads(DATA_PATH.read_text())
    client = chromadb.PersistentClient(path=str(DB_PATH))
    if reset and COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
    global _collection
    _collection = None
    col = get_collection()
    col.add(
        ids=[f"{e['city']}-{e['category']}-{i}".lower().replace(" ", "_") for i, e in enumerate(entries)],
        documents=[_doc_text(e) for e in entries],
        metadatas=[
            {k: e[k] for k in ("city", "category", "name", "area", "budget")} for e in entries
        ],
    )
    return len(entries)


def known_cities() -> list[str]:
    metas = get_collection().get(include=["metadatas"])["metadatas"]
    return sorted({m["city"] for m in metas})


def search(query: str, city: str | None = None, categories: list[str] | None = None, k: int = 6) -> list[dict]:
    """Semantic search, optionally filtered to one city and a set of categories."""
    filters = []
    if city:
        match = next((c for c in known_cities() if c.lower() == city.strip().lower()), None)
        if match is None:
            return []
        filters.append({"city": match})
    cats = [c for c in (categories or []) if c in CATEGORIES]
    if cats:
        filters.append({"category": {"$in": cats}})
    where = None if not filters else filters[0] if len(filters) == 1 else {"$and": filters}

    res = get_collection().query(query_texts=[query], n_results=k, where=where)
    return [
        {"id": i, "text": d, "score": round(1 - dist, 3), **m}
        for i, d, dist, m in zip(res["ids"][0], res["documents"][0], res["distances"][0], res["metadatas"][0])
    ]


def search_least_relevant(query: str, city: str, avoid_categories: list[str] | None = None, k: int = 4) -> list[dict]:
    """The city's entries that match the query worst, outside the requested categories.
    Used by the bad_data fault (travel.faults): same city, wrong topic, so the RAG relevance
    eval has a clear miss to catch."""
    hits = search(query, city=city, k=len(get_collection().get(where={"city": city})["ids"]))
    avoid = set(avoid_categories or [])
    pool = [h for h in hits if h["category"] not in avoid] or hits
    return pool[-k:][::-1]


class CityGuideRetriever(BaseRetriever):
    """LangChain retriever over the city guide collection.

    Going through BaseRetriever (rather than calling Chroma directly) is what makes the
    OpenInference LangChain instrumentor emit a RETRIEVER span with retrieval.documents
    (id, content, metadata incl. score) in Arize AX.
    """

    city: str | None = None
    categories: list[str] | None = None
    k: int = 6
    least_relevant: bool = False  # bad_data fault: return the worst matches instead

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        hits = (search_least_relevant(query, self.city, self.categories, k=4) if self.least_relevant
                else search(query, city=self.city, categories=self.categories, k=self.k))
        return [
            Document(
                id=h["id"],
                page_content=h["text"],
                metadata={k: h[k] for k in ("city", "category", "name", "area", "budget", "score")},
            )
            for h in hits
        ]


if __name__ == "__main__":
    n = build_index()
    print(f"Indexed {n} city-guide entries into {DB_PATH} (cities: {', '.join(known_cities())})")
    if len(sys.argv) > 1:
        for hit in search(" ".join(sys.argv[1:])):
            print(f"  {hit['score']:.2f}  {hit['city']}/{hit['category']}: {hit['name']}")
