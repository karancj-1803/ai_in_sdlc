from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv

from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

logger = logging.getLogger(__name__)

# ==========================================================
# Configuration
# ==========================================================

load_dotenv()


def _env_number(name, default, cast):
    try:
        return cast(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


CHUNK_SIZE = _env_number("HELP_CHUNK_SIZE", 2000, int)
CHUNK_OVERLAP = _env_number("HELP_CHUNK_OVERLAP", 200, int)
SECTION_THRESHOLD = _env_number("HELP_SECTION_THRESHOLD", 4000, int)
MIN_CHUNK_LENGTH = _env_number("HELP_MIN_CHUNK_LENGTH", 100, int)

# ==========================================================
# Utilities
# ==========================================================


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def load_knowledge_base(path: str | Path) -> dict:
    path = Path(path)

    logger.info("Loading knowledge base from %s", path)

    if not path.exists():
        raise FileNotFoundError(f"Knowledge base not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    logger.info("Knowledge base loaded successfully")

    return data


# ==========================================================
# Splitters
# ==========================================================


def create_recursive_splitter() -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=[
            "\n\n",
            "\n",
            ". ",
            " ",
            "",
        ],
    )


def create_markdown_splitter() -> MarkdownHeaderTextSplitter:
    return MarkdownHeaderTextSplitter(
        headers_to_split_on=[
            ("#", "document"),
            ("##", "section"),
            ("###", "subsection"),
        ]
    )


# ==========================================================
# Chunking
# ==========================================================


def process_section(
    page_name: str,
    section_content: str,
    metadata: dict,
    recursive_splitter: RecursiveCharacterTextSplitter,
    chunk_start_index: int,
) -> tuple[list[dict], int]:

    generated_chunks = []

    if not section_content.strip():
        return generated_chunks, chunk_start_index

    # ------------------------------------------------------
    # Section is small enough
    # ------------------------------------------------------

    if len(section_content) < SECTION_THRESHOLD:

        if len(section_content.strip()) >= MIN_CHUNK_LENGTH:

            generated_chunks.append(
                {
                    "chunk_id": str(uuid.uuid4()),
                    "page_name": page_name,
                    "chunk_index": chunk_start_index,
                    "document": metadata.get("document"),
                    "section": metadata.get("section"),
                    "subsection": metadata.get("subsection"),
                    "token_count": estimate_tokens(section_content),
                    "content": section_content,
                }
            )

            chunk_start_index += 1

        return generated_chunks, chunk_start_index

    # ------------------------------------------------------
    # Section needs recursive splitting
    # ------------------------------------------------------

    recursive_chunks = recursive_splitter.split_text(section_content)

    for chunk_text in recursive_chunks:

        if len(chunk_text.strip()) < MIN_CHUNK_LENGTH:
            continue

        generated_chunks.append(
            {
                "chunk_id": str(uuid.uuid4()),
                "page_name": page_name,
                "chunk_index": chunk_start_index,
                "document": metadata.get("document"),
                "section": metadata.get("section"),
                "subsection": metadata.get("subsection"),
                "token_count": estimate_tokens(chunk_text),
                "content": chunk_text,
            }
        )

        chunk_start_index += 1

    return generated_chunks, chunk_start_index


def chunk_document(
    page_name: str,
    content: str,
    recursive_splitter: RecursiveCharacterTextSplitter,
    markdown_splitter: MarkdownHeaderTextSplitter,
) -> list[dict]:

    logger.info(
        "Chunking page '%s' (length=%s chars)",
        page_name,
        len(content),
    )

    markdown_sections = markdown_splitter.split_text(content)

    logger.info(
        "Found %s markdown sections in '%s'",
        len(markdown_sections),
        page_name,
    )

    page_chunks: list[dict] = []

    chunk_index = 0

    for section in markdown_sections:

        section_content = section.page_content.strip()

        metadata = section.metadata or {}

        chunks, chunk_index = process_section(
            page_name=page_name,
            section_content=section_content,
            metadata=metadata,
            recursive_splitter=recursive_splitter,
            chunk_start_index=chunk_index,
        )

        page_chunks.extend(chunks)

    logger.info(
        "Page '%s' generated %s chunks",
        page_name,
        len(page_chunks),
    )

    return page_chunks


# ==========================================================
# Main Build Function
# ==========================================================


def build_chunks(
    knowledge_base_path: str | Path,
    output_path: str | Path,
) -> list[dict]:

    logger.info("Building chunks")

    knowledge_base = load_knowledge_base(knowledge_base_path)

    recursive_splitter = create_recursive_splitter()

    markdown_splitter = create_markdown_splitter()

    all_chunks: list[dict] = []

    for page_name, page_data in knowledge_base.items():

        if not isinstance(page_data, dict):
            continue

        content = str(page_data.get("content") or "").strip()

        url = str(page_data.get("url") or "").strip()

        if not content:
            continue

        page_chunks = chunk_document(
            page_name=page_name,
            content=content,
            recursive_splitter=recursive_splitter,
            markdown_splitter=markdown_splitter,
        )

        for chunk in page_chunks:
            chunk["url"] = url

        all_chunks.extend(page_chunks)

    logger.info(
        "Generated %s chunks from %s documents",
        len(all_chunks),
        len(knowledge_base),
    )

    output_path = Path(output_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    logger.info("Chunks saved to %s", output_path)

    print(f"Generated {len(all_chunks)} chunks")

    return all_chunks


# ==========================================================
# Standalone Execution
# ==========================================================

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
    )

    backend_root = Path(__file__).resolve().parents[2]
    knowledge_base_path = backend_root / "OLD FILES" / "knowledge_base_with_url.json"
    output_path = Path(__file__).resolve().parent / "output" / "chunks_with_url.json"

    logger.info("Running chunker")

    build_chunks(
        knowledge_base_path=knowledge_base_path,
        output_path=output_path,
    )