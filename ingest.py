#!/usr/bin/env python3
"""Build the local resume index: parse docx and chunk. (BM25 needs no embeddings.)

Usage:
    python3 ingest.py                     # uses the default Final Resume sources
    python3 ingest.py path/to/resume.docx more.docx
"""
import os, sys
import rag

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX_DIR = os.path.join(HERE, "index")

DEFAULT_SOURCES = [
    os.path.expanduser("~/Resumes/Final Resume To Use/Brandon-Pham-Resume-2026-12-24.docx"),
    os.path.expanduser("~/Resumes/Final Resume To Use/Application-Portfolio-Brandon-Pham-2026-12-24.docx"),
]


def main():
    sources = sys.argv[1:] or DEFAULT_SOURCES
    all_chunks = []
    for src in sources:
        if not os.path.exists(src):
            print(f"[ingest] SKIP missing: {src}")
            continue
        blocks = rag.extract_blocks(src)
        chunks = rag.blocks_to_chunks(blocks)
        for c in chunks:
            c["source"] = os.path.basename(src)
        print(f"[ingest] {os.path.basename(src)}: {len(blocks)} blocks -> {len(chunks)} chunks")
        all_chunks.extend(chunks)

    if not all_chunks:
        print("[ingest] no chunks produced; check the source files")
        sys.exit(1)

    rag.save_index(INDEX_DIR, all_chunks)
    print(f"[ingest] saved index: {len(all_chunks)} chunks -> {os.path.join(INDEX_DIR, 'chunks.json')}")

    print("--- sample chunks ---")
    for c in all_chunks[:8]:
        ctx = c.get("context", "")
        print(f"  [{ctx}] {c['text'][:110]}")


if __name__ == "__main__":
    main()