"""The psychology library: passages in MongoDB, found by meaning with Atlas Vector Search.

Fill it with `python -m app.ingest`.
"""

import asyncio
import logging

from pymongo.errors import PyMongoError
from pymongo.operations import SearchIndexModel

from .embed import Embedder, similarity
from .store import Store

log = logging.getLogger(__name__)

INDEX = "knowledge_vectors"
# Measured with the real library: unrelated questions reach 0.52, fitting ones 0.60 to 0.71.
MIN_SCORE = 0.62
TIMEOUT_S = 0.8


class Knowledge:
    def __init__(self, store: Store, embedder: Embedder):
        self.passages = store.db.knowledge
        self.embedder = embedder
        self._local: list[dict] | None = None

    async def create_index(self) -> bool:
        """False when the server has no vector search, such as a plain local MongoDB."""
        try:
            if [i async for i in await self.passages.list_search_indexes(INDEX)]:
                return True
            await self.passages.create_search_index(SearchIndexModel(
                name=INDEX,
                type="vectorSearch",
                definition={"fields": [{"type": "vector", "path": "vector", "numDimensions": self.embedder.size,
                                        "similarity": "cosine"}]},
            ))
            return True
        except PyMongoError as e:
            log.warning("Vector search isn't available, so passages will be compared in memory: %s", str(e)[:200])
            return False

    async def search(self, vector: list[float] | None, limit: int = 2, min_score: float = MIN_SCORE) -> list[dict]:
        if not vector:
            return []
        try:
            async with asyncio.timeout(TIMEOUT_S):
                found = await self._atlas(vector, limit) if self._local is None else self._in_memory(vector, limit)
        except (TimeoutError, PyMongoError) as e:
            log.warning("Library search failed: %s", str(e)[:200] or "timeout")
            if not isinstance(e, TimeoutError):
                await self._load_local()
                found = self._in_memory(vector, limit)
            else:
                return []
        return [p for p in found if p["score"] >= min_score]

    async def _atlas(self, vector: list[float], limit: int) -> list[dict]:
        cursor = await self.passages.aggregate([
            {"$vectorSearch": {"index": INDEX, "path": "vector", "queryVector": vector,
                               "numCandidates": max(100, limit * 20), "limit": limit}},
            {"$project": {"_id": 0, "text": 1, "title": 1, "url": 1, "score": {"$meta": "vectorSearchScore"}}},
        ])
        # Atlas reports (1 + cosine) / 2.
        return [{**p, "score": p["score"] * 2 - 1} async for p in cursor]

    async def _load_local(self) -> None:
        self._local = [p async for p in self.passages.find({}, {"_id": 0, "text": 1, "title": 1, "url": 1, "vector": 1})]

    def _in_memory(self, vector: list[float], limit: int) -> list[dict]:
        scored = [{"text": p["text"], "title": p["title"], "url": p["url"], "score": similarity(vector, p["vector"])}
                  for p in self._local]
        return sorted(scored, key=lambda p: -p["score"])[:limit]
