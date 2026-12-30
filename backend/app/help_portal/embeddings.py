from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from sentence_transformers import SentenceTransformer
from tqdm import tqdm

from app.core.env_config import env_model_reference

HELP_PORTAL_DIR = Path(__file__).resolve().parent
MODEL_PATH = env_model_reference(
    "EMBEDDING_MODEL_URL",
    HELP_PORTAL_DIR / "model" / "all-MiniLM-L6-v2",
)

BATCH_SIZE = 64

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger(__name__)


class EmbeddingService:

    def __init__(
        self,
        model_path: str = MODEL_PATH,
        batch_size: int = BATCH_SIZE,
    ):
        logger.info("Loading embedding model")

        self.model = SentenceTransformer(
            model_path
        )

        self.batch_size = batch_size

        logger.info(
            "Embedding Dimension: %s",
            self.model.get_embedding_dimension()
        )

    @staticmethod
    def load_chunks(
        file_path: str | Path,
    ) -> list[dict[str, Any]]:

        with open(
            file_path,
            "r",
            encoding="utf-8",
        ) as file:

            return json.load(file)

    @staticmethod
    def save_points(
        points: list[dict[str, Any]],
        output_path: str | Path,
    ) -> None:

        output_path = Path(output_path)

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with open(
            output_path,
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                points,
                file,
                ensure_ascii=False,
                indent=2,
            )

        logger.info(
            "Saved %s embedding points to %s",
            len(points),
            output_path,
        )

    @staticmethod
    def build_embedding_text(
        chunk: dict[str, Any],
    ) -> str:

        page_name = chunk.get("page_name") or ""
        document = chunk.get("document") or ""
        section = chunk.get("section") or ""
        subsection = chunk.get("subsection") or ""
        content = chunk.get("content") or ""
        url = chunk.get('url') or ''
        return f"""

Page Name: {page_name}

Document: {document}

Section: {section}

Subsection: {subsection}

Content:
{content}

URL:
{url}

""".strip()



    def generate_points(
        self,
        chunks: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:

        points = []

        logger.info(
            "Generating embeddings for %s chunks",
            len(chunks),
        )

        for start_idx in tqdm(
            range(0, len(chunks), self.batch_size),
            desc="Embedding",
        ):

            batch = chunks[
                start_idx : start_idx + self.batch_size
            ]

            texts = [
                self.build_embedding_text(chunk)
                for chunk in batch
            ]

            vectors = self.model.encode(
                texts,
                batch_size=self.batch_size,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )

            for chunk, vector in zip(
                batch,
                vectors,
            ):

                points.append(
                    {
                        "id": chunk["chunk_id"],
                        "vector": vector.tolist(),
                        "payload": {
                            "chunk_id": chunk["chunk_id"],
                            "page_name": chunk.get("page_name"),
                            "document": chunk.get("document"),
                            "section": chunk.get("section"),
                            "subsection": chunk.get("subsection"),
                            "url" : chunk.get('url'),
                            "chunk_index": chunk.get(
                                "chunk_index"
                            ),
                            "token_count": chunk.get(
                                "token_count"
                            ),
                            "content": chunk.get(
                                "content"
                            ),
                        },
                    }
                )

        logger.info(
            "Generated %s vectors",
            len(points),
        )

        return points


def generate_embedding_points(
    chunks_path: str | Path,
    output_path: str | Path = "embedding_points.json",
) -> list[dict[str, Any]]:

    service = EmbeddingService()

    chunks = service.load_chunks(
        chunks_path
    )

    points = service.generate_points(
        chunks
    )

    service.save_points(
        points,
        output_path,
    )

    return points


if __name__ == "__main__":

    output_dir = HELP_PORTAL_DIR / "output"
    points = generate_embedding_points(
        chunks_path=output_dir / "chunks_with_url.json",
        output_path=output_dir / "embedding_points.json",
    )

    print(
        f"\nGenerated {len(points)} embedding points"
    )

    print(
        f"Embedding Dimension: "
        f"{len(points[0]['vector'])}"
    )