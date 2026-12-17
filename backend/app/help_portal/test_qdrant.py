from pathlib import Path

from sentence_transformers import SentenceTransformer
from qdrant_client import QdrantClient

from app.env_config import env_model_reference, env_path

# =====================================================
# CONFIG
# =====================================================

COLLECTION_NAME = "help_portal_knowledge"

HELP_PORTAL_DIR = Path(__file__).resolve().parent
MODEL_PATH = env_model_reference(
    "EMBEDDING_MODEL_URL",
    HELP_PORTAL_DIR / "model" / "all-MiniLM-L6-v2",
)
QDRANT_PATH = str(env_path("QDRANT_URL", HELP_PORTAL_DIR / "qdrant_db"))


# =====================================================
# TEST
# =====================================================

def main():

    print("=" * 80)
    print("QDRANT VALIDATION TEST")
    print("=" * 80)

    # -------------------------------------------------
    # Connect
    # -------------------------------------------------

    client = QdrantClient(
        path=QDRANT_PATH
    )

    try:

        print("\n[1] COLLECTION INFO")

        collection = client.get_collection(
            COLLECTION_NAME
        )

        print(
            f"Points Count: {collection.points_count}"
        )

        print(
            f"Vector Count: {collection.indexed_vectors_count}"
        )

        # -------------------------------------------------
        # Fetch Sample Record
        # -------------------------------------------------

        print("\n[2] FETCH SAMPLE RECORD")

        records, _ = client.scroll(
            collection_name=COLLECTION_NAME,
            limit=1,
            with_payload=True,
            with_vectors=True,
        )

        if not records:
            print("No records found!")
            return

        sample = records[0]

        print(
            f"Point ID: {sample.id}"
        )

        print(
            f"Vector Dimension: {len(sample.vector)}"
        )

        print(
            f"Title: {sample.payload.get('title')}"
        )

        print(
            f"Document: {sample.payload.get('document')}"
        )

        print(
            f"Section: {sample.payload.get('section')}"
        )

        print(
            f"Subsection: {sample.payload.get('subsection')}"
        )

        # -------------------------------------------------
        # Exact Vector Search
        # -------------------------------------------------

        print("\n[3] EXACT VECTOR SEARCH")

        results = client.query_points(
            collection_name=COLLECTION_NAME,
            query=sample.vector,
            limit=3,
            with_payload=True,
        )

        for idx, hit in enumerate(
            results.points,
            start=1,
        ):
            print(
                f"{idx}. Score={hit.score:.4f} | "
                f"{hit.payload.get('title')}"
            )

        # -------------------------------------------------
        # Semantic Search
        # -------------------------------------------------

        print("\n[4] SEMANTIC SEARCH TEST")

        model = SentenceTransformer(
            MODEL_PATH
        )

        query = "FWB customs processing"

        query_vector = model.encode(
            query,
            normalize_embeddings=True
        ).tolist()

        results = client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            limit=5,
            with_payload=True,
        )

        print(
            f"\nQuery: {query}"
        )

        print("\nTop Results:\n")

        for idx, hit in enumerate(
            results.points,
            start=1,
        ):

            print("-" * 60)

            print(
                f"Rank      : {idx}"
            )

            print(
                f"Score     : {hit.score:.4f}"
            )

            print(
                f"Title     : "
                f"{hit.payload.get('title')}"
            )

            print(
                f"Document  : "
                f"{hit.payload.get('document')}"
            )

            print(
                f"Section   : "
                f"{hit.payload.get('section')}"
            )

            print(
                f"SubSection: "
                f"{hit.payload.get('subsection')}"
            )

        print("\n" + "=" * 80)
        print("SUCCESS: QDRANT VALIDATION PASSED")
        print("=" * 80)

    finally:

        client.close()


if __name__ == "__main__":
    main()