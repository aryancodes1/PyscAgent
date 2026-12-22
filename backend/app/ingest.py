"""Downloads the psychology library into MongoDB: python -m app.ingest

Safe to run again: each source is replaced as a whole. Add your own by extending SOURCES.
Check the licence first. Text only: pictures in these publications are often not free to reuse.
"""

import asyncio
import io
import re
import ssl
import sys

import certifi
import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader

from .config import get_settings
from .embed import Embedder
from .knowledge import Knowledge
from .store import Store

NIMH = "NIMH text, public domain"
VA = "Written for the US Department of Veterans Affairs. Carries no licence statement: check before commercial use"
SAMHSA = "Public domain except parts credited to others. May not be sold"

SOURCES = [
    ("A Provider's Guide to Brief Cognitive Behavioral Therapy",
     "https://www.mirecc.va.gov/visn16/docs/Therapists_Guide_to_Brief_CBTManual.pdf", VA),
    ("My Brief CBT Patient Workbook",
     "https://www.mirecc.va.gov/MIRECC/visn16/docs/mybriefcbt-patient-workbook.pdf", VA),
    ("Calming Tools to Manage Anxiety",
     "https://www.mirecc.va.gov/VISN16/docs/STOP_Worry_Clinican_Workbook.pdf", VA),
    ("Anger Management Participant Workbook",
     "https://www.veterantraining.va.gov/aims/media/AngerManagementWorkbook-508.pdf", SAMHSA),
    ("I'm So Stressed Out! Fact Sheet",
     "https://www.nimh.nih.gov/health/publications/so-stressed-out-fact-sheet", NIMH),
    ("Caring for Your Mental Health", "https://www.nimh.nih.gov/health/topics/caring-for-your-mental-health", NIMH),
    ("Depression", "https://www.nimh.nih.gov/health/publications/depression", NIMH),
    ("Generalized Anxiety Disorder",
     "https://www.nimh.nih.gov/health/publications/generalized-anxiety-disorder-gad", NIMH),
    ("Panic Disorder", "https://www.nimh.nih.gov/health/publications/panic-disorder-when-fear-overwhelms", NIMH),
    ("Psychotherapies", "https://www.nimh.nih.gov/health/topics/psychotherapies", NIMH),
]

WORDS = 130
OVERLAP = 25


def read_pdf(data: bytes) -> list[str]:
    paragraphs = []
    for page in PdfReader(io.BytesIO(data)).pages:
        text = re.sub(r"-\n(?=[a-z])", "", page.extract_text() or "")
        paragraphs += re.split(r"\n\s*\n", text)
    return paragraphs


def read_html(data: bytes) -> list[str]:
    page = BeautifulSoup(data, "html.parser")
    for tag in page(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        tag.decompose()
    body = page.find("main") or page.body or page
    return [e.get_text(" ", strip=True) for e in body.find_all(["p", "li", "h2", "h3"])]


def useful(text: str) -> bool:
    """Leaves out contents pages, reference lists, forms and page furniture."""
    words = text.split()
    if len(words) < 25:
        return False
    letters = sum(c.isalpha() or c.isspace() for c in text) / len(text)
    if letters < 0.88 or re.search(r"\.{5,}|_{5,}", text):
        return False
    citations = len(re.findall(r"\(\d{4}\)|\bdoi\b|et al\.|\bpp\.|https?:", text))
    return citations < 3


def chunk(paragraphs: list[str]) -> list[str]:
    """Passages of about WORDS words that end at a sentence, each overlapping the last a little."""
    text = " ".join(re.sub(r"\s+", " ", p).strip() for p in paragraphs if p.strip())
    chunks, current = [], []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        words = sentence.split()
        if current and len(current) + len(words) > WORDS:
            chunks.append(" ".join(current))
            current = current[-OVERLAP:]
        current += words[: WORDS * 2]
    if len(current) > OVERLAP:
        chunks.append(" ".join(current))
    return [c for c in dict.fromkeys(chunks) if useful(c)]


async def main() -> int:
    settings = get_settings()
    store, embedder = Store(settings), Embedder(settings)
    library = Knowledge(store, embedder)
    failed = 0
    tls = ssl.create_default_context(cafile=certifi.where())
    headers = {"User-Agent": "Mozilla/5.0 (compatible; personal-library-builder)"}
    async with httpx.AsyncClient(follow_redirects=True, timeout=60, verify=tls, headers=headers) as http:
        for title, url, licence in SOURCES:
            try:
                response = await http.get(url)
                response.raise_for_status()
                is_pdf = response.content[:5] == b"%PDF-"
                passages = chunk(read_pdf(response.content) if is_pdf else read_html(response.content))
                if not passages:
                    raise ValueError("no readable text found")
                vectors = await embedder.passages(passages)
                if vectors is None:
                    raise RuntimeError("the embedding model could not be loaded")
                await library.passages.delete_many({"title": title})
                await library.passages.insert_many([
                    {"title": title, "url": url, "licence": licence, "text": text, "vector": vector}
                    for text, vector in zip(passages, vectors, strict=True)])
                print(f"ok    {title}: {len(passages)} passages")
            except Exception as e:
                failed += 1
                print(f"FAIL  {title}: {type(e).__name__}: {str(e)[:200]}")
    if await library.passages.count_documents({}):
        print("Vector search index:", "ready or being built" if await library.create_index() else "not available here")
    await store.close()
    return int(failed == len(SOURCES))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
