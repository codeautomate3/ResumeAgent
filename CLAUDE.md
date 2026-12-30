# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
./start.sh                          # build index if missing, then serve http://127.0.0.1:8090
env -u PYTHONPATH python3 ingest.py # rebuild index/chunks.json from default .docx sources
env -u PYTHONPATH python3 ingest.py "/path/a.docx" "/path/b.docx"  # ingest custom files
env -u PYTHONPATH python3 server.py # serve UI + /ask (honors RESUME_AGENT_PORT)
```

Always run Python with `env -u PYTHONPATH`: a stray `PYTHONPATH` on this machine points Python 3.9 at Python 3.14 site-packages and breaks imports. `start.sh` does this automatically. There is no test suite and no build step.

## Architecture

A local-only RAG app that answers recruiter questions about Brandon Pham's resume. No web framework, no vector store, no cloud calls. Three Python files share one module:

- **`rag.py`** — the library everything else imports. Contains docx parsing (`extract_blocks` walks the document body in order so tables stay in place), heuristic chunking (`blocks_to_chunks` tags each chunk with role/section context and flushes at ~550 chars), pure-Python BM25 (tokenize + stopwords inline), index load/save, grounded prompt construction, and the OpenAI-compatible LLM POST (`call_llm`).
- **`ingest.py`** — CLI that parses the source `.docx` files, attaches a `source` filename to each chunk, and writes `index/chunks.json`. Default sources are `~/Resumes/Final Resume To Use/*.docx` expanded with `os.path.expanduser`; `data/` is unused. `index/chunks.json` contains resume PII (phone, email, address) and is gitignored; never commit it.
- **`server.py`** — stdlib `ThreadingHTTPServer` bound to `127.0.0.1`. Loads `chunks.json` at startup and rebuilds BM25 in memory; BM25 is not persisted. Serves `static/index.html` at `/`, `GET /health`, and `POST /ask` (`{question, k?}` → `{question, answer, sources}` with normalized 0..1 relevance for display). `/ask` awaits the LLM synchronously.
- **`static/index.html`** — self-contained single-page UI, no build step.

Key constraints when editing:

- **Answer grounding is product-critical.** `build_prompt` in `rag.py` restricts the model to retrieved excerpts, forbids inventing experience, and forbids em dashes/en dashes in output. Preserve these instructions if you touch the prompt.
- **Local-only inference.** LLM requests go to the llama-server router at `127.0.0.1:8001` with model alias `qwen4-35B-A3B-UD-Q5-local` and a 180s timeout. If `/ask` errors, check the router with `curl -s http://127.0.0.1:8001/v1/models`. The app itself does not start or depend on the model loader code; it only consumes the `/v1` endpoint.
- **Pure stdlib + `python-docx` only** for retrieval and parsing. Avoid introducing numpy/torch/transformers dependencies.
- Resume content lives outside this directory; rebuild the index after the source `.docx` files change, then restart the server.