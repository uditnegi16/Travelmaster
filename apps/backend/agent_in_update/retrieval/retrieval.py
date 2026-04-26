"""
RAG retrieval module — uses HuggingFace Inference API for embeddings.
No local model loading — stays within Lambda 250MB size limit.

Place this file at:
apps/backend/agent_in_update/retrieval/retrieval.py
"""

import os
import json
import logging
import urllib.request

log = logging.getLogger(__name__)

HF_API_URL = "https://api-inference.huggingface.co/pipeline/feature-extraction/sentence-transformers/all-MiniLM-L6-v2"


def _get_embedding(text: str) -> list:
    """Get embedding from HuggingFace Inference API — no local model needed."""
    hf_token = os.getenv("HF_TOKEN", "")
    headers = {"Content-Type": "application/json"}
    if hf_token:
        headers["Authorization"] = f"Bearer {hf_token}"

    payload = json.dumps({"inputs": text}).encode("utf-8")
    req = urllib.request.Request(HF_API_URL, data=payload, headers=headers)

    with urllib.request.urlopen(req, timeout=10) as resp:
        result = json.loads(resp.read())

    # HF returns nested list for batched input — flatten if needed
    if isinstance(result, list) and isinstance(result[0], list):
        return result[0]
    return result


def retrieve_travel_context(user_query: str, top_k: int = 3) -> str:
    """
    Embeds the user query via HuggingFace API and retrieves top_k most
    relevant knowledge chunks from Supabase pgvector.

    Returns a formatted string to inject into the Composer prompt.
    """
    try:
        from supabase import create_client

        supabase_url = os.getenv("SUPABASE_URL", "")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")

        if not supabase_url or not supabase_key:
            log.warning("[RAG] Supabase env vars not set — skipping retrieval")
            return ""

        embedding = _get_embedding(user_query)

        supabase = create_client(supabase_url, supabase_key)

        result = supabase.schema("duosi").rpc(
            "match_travel_knowledge",
            {
                "query_embedding": embedding,
                "match_count": top_k,
            },
        ).execute()

        rows = getattr(result, "data", None) or []

        if not rows:
            log.info("[RAG] No matching knowledge found")
            return ""

        chunks = [row.get("content", "") for row in rows if row.get("content")]
        context = "\n\n---\n\n".join(chunks)

        log.info(f"[RAG] Retrieved {len(chunks)} knowledge chunks")
        return context

    except Exception as e:
        log.warning(f"[RAG] Retrieval failed (non-fatal): {e}")
        return ""