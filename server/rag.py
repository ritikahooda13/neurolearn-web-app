"""Lightweight RAG: chunking + BM25 ranking (no heavy ML dependencies)."""
import io
import math
import re
from collections import Counter

_TOKEN = re.compile(r"[\w']+", re.UNICODE)


def tok(s: str):
    return [t for t in _TOKEN.findall(s.lower()) if len(t) > 1]


def extract(name: str, data: bytes) -> str:
    if name.lower().endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((p.extract_text() or "") for p in reader.pages)
    return data.decode("utf-8", errors="ignore")


def chunk(text: str, size: int = 900, overlap: int = 150):
    text = re.sub(r"[ \t]+", " ", text).strip()
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    out, cur = [], ""
    for p in paras:
        while len(p) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(p[:size])
            p = p[size - overlap:]
        if len(cur) + len(p) + 2 <= size:
            cur = (cur + "\n\n" + p).strip()
        else:
            if cur:
                out.append(cur)
            cur = p
    if cur:
        out.append(cur)
    return out


def search(query: str, rows, k: int = 4):
    """rows: [{'text':..., 'name':...}]. Returns top-k with BM25 score."""
    q = set(tok(query))
    docs = [tok(r["text"]) for r in rows]
    n = len(docs)
    if not n or not q:
        return []
    avg = sum(len(d) for d in docs) / n or 1
    df = Counter()
    for d in docs:
        df.update(set(d))
    scored = []
    for r, d in zip(rows, docs):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * 2.5 / (tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avg))
        if s > 0:
            scored.append((s, r))
    scored.sort(key=lambda x: -x[0])
    return [dict(r, score=round(s, 3)) for s, r in scored[:k]]
