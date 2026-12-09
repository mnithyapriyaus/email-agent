"""RAG step 2: find the reply templates that best match an email.

Try it on its own:
    python -m app.rag.retrieve "asked to upload scholarship documents"
"""
from langsmith import traceable  # shows this step in LangSmith traces (does nothing when tracing is off)
import sys

from app.rag.ingest import get_collection

MAX_DISTANCE = 0.8  # cosine distance: 0 = identical, 1 = unrelated. Weaker matches are dropped.


@traceable(run_type="retriever", name="retrieve_templates")
def retrieve(query: str, k: int = 2, embedding_function=None) -> list[dict]:
    """Return up to k templates as dicts: source, title, body, distance (closest first)."""
    if not query or not query.strip():
        return []
    collection = get_collection(embedding_function)
    if collection.count() == 0:
        raise RuntimeError("The template store is empty. Run: python -m app.rag.ingest")
    result = collection.query(query_texts=[query[:1000]], n_results=min(k, collection.count()))
    hits = []
    for meta, distance in zip(result["metadatas"][0], result["distances"][0]):
        if distance <= MAX_DISTANCE:
            hits.append({"source": meta["source"], "title": meta["title"],
                         "body": meta["body"], "distance": round(distance, 3)})
    return hits


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "asked to submit a report by a deadline"
    for hit in retrieve(question, k=3):
        print(f"{hit['distance']:.3f}  {hit['source']}  -  {hit['title']}")
