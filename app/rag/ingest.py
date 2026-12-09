"""RAG step 1: load the reply templates into a ChromaDB vector store.

Run once (and again whenever you change a template), from the email-agent folder:
    python -m app.rag.ingest

Each template is short, so each one is ONE chunk. The text that gets embedded is
"title + use_when + body", so a search like "asked to submit a report by Friday"
finds the template meant for that situation. The file name is kept as metadata
so every draft can say which template it used.
"""
from pathlib import Path

import chromadb

ROOT = Path(__file__).resolve().parent.parent.parent
TEMPLATES_DIR = ROOT / "data" / "templates"
CHROMA_DIR = ROOT / "data" / "chroma"
COLLECTION = "reply_templates"


def load_templates(folder: Path = TEMPLATES_DIR) -> list[dict]:
    """Read every template .md file (except README) into a dict."""
    templates = []
    for path in sorted(folder.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        header, _, body = path.read_text(encoding="utf-8").strip().partition("\n\n")
        meta = {}
        for line in header.splitlines():
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
        templates.append({
            "id": path.stem,
            "source": path.name,
            "title": meta.get("title", path.stem),
            "use_when": meta.get("use_when", ""),
            "body": body.strip(),
        })
    return templates


def get_collection(embedding_function=None):
    """Open (or create) the ChromaDB collection stored in data/chroma.

    With no embedding_function, ChromaDB uses its built-in small model
    (all-MiniLM-L6-v2). It downloads about 80 MB the first time - that is normal.
    """
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    kwargs = {"name": COLLECTION, "metadata": {"hnsw:space": "cosine"}}
    if embedding_function is not None:
        kwargs["embedding_function"] = embedding_function
    return client.get_or_create_collection(**kwargs)


def ingest(embedding_function=None) -> int:
    """Embed all templates and store them. Safe to run again (upsert replaces old copies)."""
    templates = load_templates()
    collection = get_collection(embedding_function)
    collection.upsert(
        ids=[t["id"] for t in templates],
        documents=[f"{t['title']}. {t['use_when']}\n\n{t['body']}" for t in templates],
        metadatas=[{"source": t["source"], "title": t["title"], "body": t["body"]} for t in templates],
    )
    return len(templates)


if __name__ == "__main__":
    n = ingest()
    print(f"Stored {n} templates in {CHROMA_DIR} (collection '{COLLECTION}')")
