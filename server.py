#!/usr/bin/env python3
"""Local Resume Agent server.

Serves a single-page UI and a /ask endpoint that retrieves from the local BM25
index and answers with the local Qwen4 model. Binds to 127.0.0.1 only.

Usage:
    python3 server.py            # listens on http://127.0.0.1:8090
    RESUME_AGENT_PORT=9100 python3 server.py
"""
import os, sys, json
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

import rag

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX_DIR = os.path.join(HERE, "index")
STATIC = os.path.join(HERE, "static")
PORT = int(os.environ.get("RESUME_AGENT_PORT", "8090"))

chunks = None
bm25 = None


def _relevance(retrieved):
    """Normalize BM25 scores of the retrieved set to 0..1 for display only."""
    if not retrieved:
        return []
    scores = [s for _c, s in retrieved]
    lo, hi = min(scores), max(scores)
    if hi <= lo:
        return [1.0 for _ in scores]
    return [(s - lo) / (hi - lo) for s in scores]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("[server] " + (fmt % args) + "\n")

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            with open(os.path.join(STATIC, "index.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif path == "/health":
            self._send(200, {"status": "ok", "chunks": len(chunks) if chunks else 0})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path != "/ask":
            self._send(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
            question = (data.get("question") or "").strip()
            if not question:
                self._send(400, {"error": "empty question"})
                return
            k = int(data.get("k", 5))
            answer, retrieved = rag.answer(question, chunks, bm25, k=k)
            rel = _relevance(retrieved)
            self._send(200, {
                "question": question,
                "answer": answer,
                "sources": [
                    {
                        "context": c.get("context", ""),
                        "text": c.get("text", ""),
                        "score": round(r, 3),
                    }
                    for (c, _s), r in zip(retrieved, rel)
                ],
            })
        except Exception as e:  # surface the error to the UI instead of hanging
            self._send(500, {"error": str(e)})


def main():
    global chunks, bm25
    if not os.path.exists(os.path.join(INDEX_DIR, "chunks.json")):
        print("[server] index not found. Run: python3 ingest.py")
        sys.exit(1)
    chunks = rag.load_index(INDEX_DIR)
    bm25 = rag.build_bm25(chunks)
    print(f"[server] loaded {len(chunks)} chunks, BM25 ready")
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"[server] listening on http://127.0.0.1:{PORT}")
    srv.serve_forever()


if __name__ == "__main__":
    main()