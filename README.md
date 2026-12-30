# Resume Agent

A simple, self-contained RAG (retrieval-augmented generation) AI example that
runs entirely on your local machine. It serves a recruiter-facing Q&A page: a
recruiter (or you) types a question like "What's his React experience?" and an
agent answers using only the real content of your resume and portfolio, and
shows the source excerpts it used. Nothing leaves this machine.

## How it works (Phase 1)

- **Parse + chunk:** `ingest.py` reads the `.docx` files, splits them into
  context-tagged chunks (summary, skills, each role, each project).
- **Retrieve:** pure-Python BM25 ranks the chunks for a question. No torch, no
  transformers, no numpy, so it runs on a plain `python3` with only `python-docx`.
- **Answer:** the local llama-server router (Qwen4-35B-A3B) on `127.0.0.1:8001`
  answers from only the retrieved excerpts, and the system prompt forbids
  inventing experience and forbids em dashes.

## Run it

```bash
./start.sh                 # builds the index if needed, serves http://127.0.0.1:8090
```

Or manually:

```bash
env -u PYTHONPATH python3 ingest.py    # (re)build the index from the resume files
env -u PYTHONPATH python3 server.py    # serve the UI
```

> The `env -u PYTHONPATH` matters on this machine: a stray `PYTHONPATH` points
> Python 3.9 at Python 3.14 site-packages and breaks numpy/transformers imports.
> `start.sh` clears it for you.

## Where the resume files live

The resume content is **not** stored in this app directory. `ingest.py` reads
these two files by default (see `DEFAULT_SOURCES` in `ingest.py`):

```
~/Resumes/Final Resume To Use/Brandon-Pham-Resume-2026-12-24.docx
~/Resumes/Final Resume To Use/Application-Portfolio-Brandon-Pham-2026-12-24.docx
```

- The `data/` folder is unused. You do not need to create or populate it.
- The built index `index/chunks.json` is gitignored because it contains personal
  contact details from the resume. If it exists locally, no ingest step is
  needed just to run the app. Rebuild it whenever the resume changes (or a
  fresh clone is missing the index).

## Update after a resume change

Edit or swap the source files, then rebuild:

```bash
env -u PYTHONPATH python3 ingest.py
# or point at specific files:
env -u PYTHONPATH python3 ingest.py "/path/to/new-resume.docx" "/path/to/portfolio.docx"
```

Then restart the server.

## Files

- `rag.py` — parsing, chunking, BM25, grounded prompting, LLM call.
- `ingest.py` — builds `index/chunks.json` from the source `.docx` files.
- `server.py` — serves the UI and the `/ask` endpoint (binds to 127.0.0.1).
- `static/index.html` — the single-page UI (self-contained, no build step).
- `index/chunks.json` — the built index.

## Inference

The app does local inference only. There is no cloud API call anywhere in the
code.

- **Client side** (`rag.py`): POSTs to `http://127.0.0.1:8001/v1/chat/completions`
  with model alias `qwen4-35B-A3B-UD-Q5-local`, `temperature=0.2`,
  `max_tokens=1800`, non-streaming. Retrieval is BM25 in pure Python; the LLM
  only sees the top-k retrieved excerpts.
- **Backend**: the llama.cpp router
  (`llama-server --models-preset ~/llama.cpp/llama-models.ini --models-max 1 --port 8001`).
  It exposes an OpenAI-compatible `/v1` API on port 8001 and loads one model at
  a time from that preset file.
- **Model**: the `qwen4-35B-A3B-UD-Q5-local` alias maps to
  `~/llama.cpp/Qwen4-35B-A3B-UD-Q5_K_M-00001-of-00002.gguf`
  (Qwen4 35B A3B, Q5_K_M quant, ~56B params, 131072 ctx, MTP speculative
  decoding, 99 GPU layers).

If `/ask` returns an error, first check the router and that this alias is loaded:

```bash
curl -s http://127.0.0.1:8001/v1/models | grep -o '"id":"[^"]*"'
```

## Requirements

- `python-docx` (already installed).
- The local llama-server router running on `127.0.0.1:8001` with the
  `qwen4-35B-A3B-UD-Q5-local` model loaded (see Inference above).

## Next phases

- **Phase 2:** multi-file upload so any user can add resume + supplements.
  `ingest.py` already accepts arbitrary file paths, so this is mostly a UI +
  per-user index wrapper.
- **Phase 3:** a public front door (needs a hosting decision; conflicts with the
  local-first rule, so that's a separate call).