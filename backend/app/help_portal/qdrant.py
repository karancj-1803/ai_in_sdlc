from __future__ import annotations

import json
import logging
from pathlib import Path

from dotenv import load_dotenv

from app.core.env_config import PROJECT_ROOT, env_path

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    PointStruct,
    VectorParams,
)

# =====================================================
# CONFIG
# =====================================================

COLLECTION_NAME = "help_portal_knowledge_with_url"

VECTOR_SIZE = 384

load_dotenv(PROJECT_ROOT / ".env")

EMBEDDINGS_FILE = env_path(
    "HELP_PORTAL_EMBEDDINGS_FILE",
    Path(__file__).resolve().parent / "output" / "embedding_points.json",
)
QDRANT_PATH = env_path("QDRANT_URL", Path(__file__).resolve().parent / "qdrant_db")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger(__name__)


# =====================================================
# QDRANT MANAGER
# =====================================================

class QdrantManager:

    def __init__(
        self,
    ):
        logger.info(
            "Connecting to Qdrant (%s:%s)",
        )

        self.client = QdrantClient(
            path=str(QDRANT_PATH)
        )

    # -------------------------------------------------

    def create_collection(
        self,
        collection_name: str = COLLECTION_NAME,
    ) -> None:

        collections = (
            self.client.get_collections()
        )

        existing = {
            item.name
            for item in collections.collections
        }

        if collection_name in existing:

            logger.info(
                "Collection already exists: %s",
                collection_name,
            )

            return

        logger.info(
            "Creating collection: %s",
            collection_name,
        )

        self.client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(
                size=VECTOR_SIZE,
                distance=Distance.COSINE,
            ),
        )

        logger.info(
            "Collection created successfully"
        )

    # -------------------------------------------------

    @staticmethod
    def load_embedding_points(
        file_path: str | Path,
    ) -> list[dict]:

        file_path = Path(file_path)

        logger.info(
            "Loading embedding points from %s",
            file_path,
        )

        with open(
            file_path,
            "r",
            encoding="utf-8",
        ) as file:

            points = json.load(file)

        logger.info(
            "Loaded %s embedding points",
            len(points),
        )

        return points

    # -------------------------------------------------

    def upsert_points(
        self,
        embedding_points: list[dict],
        collection_name: str = COLLECTION_NAME,
        batch_size: int = 200,
    ) -> None:

        total_points = len(
            embedding_points
        )

        logger.info(
            "Uploading %s vectors",
            total_points,
        )

        for start in range(
            0,
            total_points,
            batch_size,
        ):

            batch = embedding_points[
                start : start + batch_size
            ]

            qdrant_points = []

            for point in batch:

                qdrant_points.append(
                    PointStruct(
                        id=point["id"],
                        vector=point["vector"],
                        payload=point["payload"],
                    )
                )

            self.client.upsert(
                collection_name=collection_name,
                points=qdrant_points,
                wait=True,
            )

            logger.info(
                "Uploaded %s/%s points",
                min(
                    start + batch_size,
                    total_points,
                ),
                total_points,
            )

        logger.info(
            "All vectors uploaded successfully"
        )

    # -------------------------------------------------

    def collection_count(
        self,
        collection_name: str = COLLECTION_NAME,
    ) -> int:

        info = self.client.get_collection(
            collection_name
        )

        return info.points_count


# =====================================================
# MAIN
# =====================================================

def build_vector_database():

    qdrant = QdrantManager()

    qdrant.create_collection()

    embedding_points = (
        qdrant.load_embedding_points(
            EMBEDDINGS_FILE
        )
    )

    qdrant.upsert_points(
        embedding_points
    )

    count = qdrant.collection_count()

    logger.info(
        "Collection contains %s vectors",
        count,
    )

    return count


if __name__ == "__main__":

    total = build_vector_database()

    print(
        f"\nIndexed Vectors: {total}"
    )