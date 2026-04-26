"""
Run this ONCE locally to embed knowledge base files into Supabase.
Usage: python embed_knowledge.py
"""

import os
import uuid
import glob
from pathlib import Path
from dotenv import load_dotenv

load_dotenv("apps/backend/mlops/.env")

from supabase import create_client
from sentence_transformers import SentenceTransformer

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
model = SentenceTransformer("all-MiniLM-L6-v2")  # 384 dimensions, free, no API key

KNOWLEDGE_DIR = Path("apps/backend/knowledge_base")


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    """Split text into overlapping chunks."""
    words = text.split()
    chunks = []
    i = 0
    while i < len(words):
        chunk = " ".join(words[i : i + chunk_size])
        chunks.append(chunk)
        i += chunk_size - overlap
    return chunks


def get_destination(filename: str) -> str:
    name = Path(filename).stem
    mapping = {
        "goa": "Goa",
        "rajasthan": "Rajasthan",
        "mumbai": "Mumbai",
        "delhi": "Delhi",
        "budget_india": "India",
        "monsoon_travel": "India",
    }
    return mapping.get(name, name.replace("_", " ").title())


def get_category(filename: str) -> str:
    name = Path(filename).stem
    if "budget" in name:
        return "budget"
    if "monsoon" in name:
        return "seasonal"
    return "destination"


def main():
    md_files = list(KNOWLEDGE_DIR.glob("*.md"))
    if not md_files:
        print(f"No .md files found in {KNOWLEDGE_DIR}")
        return

    print(f"Found {len(md_files)} knowledge base files")

    # Clear existing knowledge
    supabase.schema("duosi").table("travel_knowledge").delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
    print("Cleared existing knowledge base")

    total_chunks = 0
    for md_file in md_files:
        content = md_file.read_text(encoding="utf-8")
        destination = get_destination(md_file.name)
        category = get_category(md_file.name)
        chunks = chunk_text(content)

        print(f"Processing {md_file.name} → {len(chunks)} chunks")

        for chunk in chunks:
            embedding = model.encode(chunk).tolist()
            supabase.schema("duosi").table("travel_knowledge").insert({
                "id": str(uuid.uuid4()),
                "destination": destination,
                "category": category,
                "content": chunk,
                "embedding": embedding,
            }).execute()
            total_chunks += 1

    print(f"\n✅ Done. Inserted {total_chunks} chunks into duosi.travel_knowledge")


if __name__ == "__main__":
    main()