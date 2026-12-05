"""Vector store abstraction for M6: Qdrant REST API with in-memory fallback."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from services.kb.src.embeddings import VECTOR_DIM, cosine_similarity


@dataclass
class VectorHit:
    chunk_id: str
    score: float
    payload: dict[str, Any]


def _point_uuid(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


class VectorStore:
    """Hybrid-ready vector store backed by Qdrant HTTP API or in-memory index."""

    def __init__(
        self,
        qdrant_url: str | None = None,
        collection_name: str | None = None,
    ) -> None:
        self.qdrant_url = (
            qdrant_url if qdrant_url is not None else os.getenv("QDRANT_URL", "")
        ).rstrip("/")
        self.collection_name = collection_name or os.getenv("QDRANT_COLLECTION") or "idea_chunks"
        self._memory: dict[str, tuple[list[float], dict[str, Any]]] = {}
        self._collection_ready = False

    async def ensure_collection(self) -> None:
        if not self.qdrant_url or self._collection_ready:
            return
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{self.qdrant_url}/collections/{self.collection_name}")
            if resp.status_code == 404:
                create_resp = await client.put(
                    f"{self.qdrant_url}/collections/{self.collection_name}",
                    json={"vectors": {"size": VECTOR_DIM, "distance": "Cosine"}},
                )
                create_resp.raise_for_status()
            else:
                resp.raise_for_status()
        self._collection_ready = True

    async def upsert_points(
        self,
        points: list[tuple[str, list[float], dict[str, Any]]],
    ) -> None:
        """Upsert (chunk_id, vector, metadata_payload) points idempotently."""
        if not points:
            return
        for chunk_id, vec, payload in points:
            self._memory[chunk_id] = (vec, dict(payload))

        if not self.qdrant_url:
            return

        await self.ensure_collection()
        batch_size = 100
        async with httpx.AsyncClient(timeout=20.0) as client:
            for start in range(0, len(points), batch_size):
                batch = points[start : start + batch_size]
                body = {
                    "points": [
                        {
                            "id": _point_uuid(chunk_id),
                            "vector": vec,
                            "payload": {"chunk_id": chunk_id, **{str(k): v for k, v in payload.items()}},
                        }
                        for chunk_id, vec, payload in batch
                    ]
                }
                resp = await client.put(
                    f"{self.qdrant_url}/collections/{self.collection_name}/points?wait=true",
                    json=body,
                )
                resp.raise_for_status()

    async def search(
        self,
        query_vector: list[float],
        limit: int = 25,
        source: str | None = None,
        niche: str | None = None,
    ) -> list[VectorHit]:
        """Return top vector matches filtered optionally by source or niche."""
        if self.qdrant_url:
            try:
                await self.ensure_collection()
                must_filters: list[dict[str, Any]] = []
                if source:
                    must_filters.append({"key": "source", "match": {"value": source}})
                if niche:
                    must_filters.append({"key": "niche", "match": {"value": niche}})
                body: dict[str, Any] = {
                    "vector": query_vector,
                    "limit": limit,
                    "with_payload": True,
                }
                if must_filters:
                    body["filter"] = {"must": must_filters}

                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(
                        f"{self.qdrant_url}/collections/{self.collection_name}/points/search",
                        json=body,
                    )
                    resp.raise_for_status()
                    results = resp.json().get("result") or []
                    return [
                        VectorHit(
                            chunk_id=str(item["payload"]["chunk_id"]),
                            score=float(item["score"]),
                            payload=dict(item["payload"]),
                        )
                        for item in results
                        if isinstance(item.get("payload"), dict)
                    ]
            except httpx.HTTPError:
                pass  # Fallback to in-memory mirror if Qdrant temporarily unreachable

        hits: list[VectorHit] = []
        for chunk_id, (vec, payload) in self._memory.items():
            if source and payload.get("source") != source:
                continue
            if niche and payload.get("niche") != niche and niche not in (payload.get("niche_tags") or []):
                continue
            sim = cosine_similarity(query_vector, vec)
            hits.append(VectorHit(chunk_id=chunk_id, score=sim, payload=payload))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:limit]

    async def ping(self) -> bool:
        if not self.qdrant_url:
            return True
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self.qdrant_url}/healthz")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False
