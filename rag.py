"""Shared library for the Resume Agent.

Design notes (Phase 1):
  - Retrieval is pure-Python BM25 over the resume chunks. No torch, no
    transformers, no numpy. That keeps this running on any plain python3 with
    only python-docx installed, which sidesteps the mixed 3.9/3.14 environment
    on this machine.
  - Answers come from the local llama-server router (Qwen4-35B-A3B) on
    127.0.0.1:8001. Nothing here calls a cloud service.
"""
import os, re, json, math
from collections import Counter, defaultdict

LLM_URL = "http://127.0.0.1:8001/v1/chat/completions"
LLM_MODEL = "qwen4-35B-A3B-UD-Q5-local"


# ---------------------------------------------------------------------------
# Resume parsing + chunking
# ---------------------------------------------------------------------------

def extract_blocks(docx_path):
    """Return document-ordered blocks as (kind, text); kind is 'p' or 't'.

    Iterating the body directly keeps paragraphs and tables in true order, so a
    skills table is not accidentally moved to the end.
    """
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    from docx.oxml.ns import qn

    d = docx.Document(docx_path)
    blocks = []
    for child in d.element.body.iterchildren():
        if child.tag == qn("w:p"):
            blocks.append(("p", Paragraph(child, d).text))
        elif child.tag == qn("w:tbl"):
            tbl = Table(child, d)
            cells = []
            for row in tbl.rows:
                rowtext = " ".join(c.text.strip() for c in row.cells if c.text.strip())
                if rowtext:
                    cells.append(rowtext)
            if cells:
                blocks.append(("t", " | ".join(cells)))
    return blocks


_MAJOR_SECTION_WORDS = (
    "SUMMARY", "SKILLS", "EDUCATION", "CERTIFICATION", "PROJECT", "AWARD",
    "AFFILIATION", "INTEREST", "TECHNICAL", "PROFESSIONAL", "CORE", "PUBLIC",
    "PUBLICATION", "PATENT", "VOLUNTEER",
)


def blocks_to_chunks(blocks):
    """Group resume lines into retrievable chunks, each tagged with context."""
    chunks = []
    section = ""
    role = ""
    buf = []

    def buf_len():
        return sum(len(x) for x in buf)

    def flush():
        nonlocal buf
        text = " ".join(x.strip() for x in buf if x.strip())
        if text:
            ctx = " - ".join([c for c in [role, section] if c])
            chunks.append({"text": text, "context": ctx})
        buf = []

    for _kind, text in blocks:
        t = (text or "").strip()
        if not t:
            continue
        is_role = bool(re.search(r"(19|20)\d{2}\s*[-\u2013\u2014]\s*(present|\d{4})", t, re.I))
        is_header = (
            len(t) <= 60 and t.isupper() and not t.startswith(("\u2022", "-"))
            and not is_role
        )
        if is_header:
            flush()
            section = t
            if any(w in t for w in _MAJOR_SECTION_WORDS):
                role = ""
        elif is_role:
            flush()
            role = re.sub(r"\s*\t\s*", " ", t)
        else:
            buf.append(t)
            if buf_len() > 550:
                flush()
    flush()
    return chunks


# ---------------------------------------------------------------------------
# BM25 retrieval (pure python)
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOP = set(
    "a an the and or of to in for on with is are was were be been it its this "
    "that these those as by at from do does did have has had i you he she they "
    "we his her their my our your his".split()
)


def tokenize(text):
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP]


class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.docs = docs
        self.N = len(docs)
        self.doc_len = [len(d) for d in docs]
        self.avgdl = sum(self.doc_len) / max(1, self.N)
        self.tf = [Counter(d) for d in docs]
        df = defaultdict(int)
        for d in docs:
            for term in set(d):
                df[term] += 1
        self.idf = {
            term: math.log(1 + (self.N - n + 0.5) / (n + 0.5))
            for term, n in df.items()
        }

    def search(self, query, k=5):
        qt = tokenize(query)
        scores = []
        for i in range(self.N):
            s = 0.0
            dl = self.doc_len[i] or 1
            for term in qt:
                idf = self.idf.get(term)
                if idf is None:
                    continue
                f = self.tf[i].get(term, 0)
                if f == 0:
                    continue
                s += idf * (f * (self.k1 + 1)) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            scores.append(s)
        ranked = sorted(range(self.N), key=lambda i: -scores[i])[:k]
        return ranked, scores


def build_bm25(chunks):
    docs = [tokenize((c.get("context", "") + " " + c.get("text", ""))) for c in chunks]
    return BM25(docs)


# ---------------------------------------------------------------------------
# Index persistence (chunks only; BM25 is rebuilt from them at startup)
# ---------------------------------------------------------------------------

def save_index(index_dir, chunks):
    os.makedirs(index_dir, exist_ok=True)
    with open(os.path.join(index_dir, "chunks.json"), "w") as f:
        json.dump(chunks, f, indent=2)


def load_index(index_dir):
    with open(os.path.join(index_dir, "chunks.json")) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Grounded answering
# ---------------------------------------------------------------------------

def build_prompt(question, retrieved):
    parts = []
    for i, (c, _score) in enumerate(retrieved, 1):
        ctx = c.get("context", "")
        label = f"[Excerpt {i}]" + (f" | {ctx}" if ctx else "")
        parts.append(f"{label}\n{c.get('text', '')}")
    ctx_block = "\n\n".join(parts)
    system = (
        "You are a precise career assistant for Brandon Pham. Answer the question using "
        "ONLY the resume excerpts provided. Be specific and concrete: name the real tools, "
        "projects, numbers, and titles that appear in the excerpts. If the excerpts do not "
        "contain the answer, say so plainly and never invent experience. Answer in tight, "
        "professional prose, about 2 to 5 sentences. Do not use bullet lists unless the "
        "question asks for them. Never use em dashes or en dashes; use commas, periods, or "
        "parentheses instead."
    )
    user = (
        f"Resume excerpts:\n\n{ctx_block}\n\nQuestion: {question}\n\n"
        f"Answer in 2 to 5 sentences, grounded in the excerpts above:"
    )
    return system, user


def call_llm(system, user, max_tokens=1800, temperature=0.2):
    import urllib.request
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    req = urllib.request.Request(
        LLM_URL,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read().decode())
    msg = data["choices"][0]["message"]
    content = (msg.get("content") or "").strip()
    if not content:
        content = (msg.get("reasoning_content") or "").strip()
    return content or "(no answer returned)"


def answer(question, chunks, bm25, k=5):
    ranked, scores = bm25.search(question, k=k)
    retrieved = [(chunks[i], scores[i]) for i in ranked]
    system, user = build_prompt(question, retrieved)
    ans = call_llm(system, user)
    return ans, retrieved