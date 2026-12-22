"""Turns text into vectors on this computer, so nobody's words go to another service for it."""

import asyncio
import logging

from .config import Settings, get_settings

log = logging.getLogger(__name__)


class Embedder:
    size = 384

    def __init__(self, settings: Settings):
        self.settings = settings
        self._model = None
        self._lock = asyncio.Lock()
        self._broken = False

    async def _load(self):
        async with self._lock:
            if self._model is None and not self._broken:
                def load():
                    from fastembed import TextEmbedding

                    return TextEmbedding(
                        self.settings.embedding_model, cache_dir=str(self.settings.model_cache),
                        threads=self.settings.embedding_threads, enable_cpu_mem_arena=False)

                try:
                    self._model = await asyncio.to_thread(load)
                except Exception as e:
                    self._broken = True
                    log.error("The embedding model could not be loaded, so recall and the knowledge base are off: %s", e)
        return self._model

    async def query(self, text: str) -> list[float] | None:
        if not (model := await self._load()):
            return None
        return await asyncio.to_thread(lambda: next(iter(model.query_embed([text]))).tolist())

    async def passages(self, texts: list[str]) -> list[list[float]] | None:
        if not (model := await self._load()):
            return None
        return await asyncio.to_thread(lambda: [v.tolist() for v in model.embed(texts)])


def similarity(a: list[float], b: list[float]) -> float:
    """The vectors have length 1, so this is the cosine."""
    return sum(x * y for x, y in zip(a, b, strict=True))


if __name__ == "__main__":  # python -m app.embed: download the model ahead of time
    assert asyncio.run(Embedder(get_settings()).query("hello")), "the embedding model could not be loaded"
