from __future__ import annotations

import logging
from pathlib import Path

from sentence_transformers import SentenceTransformer
from qdrant_client import QdrantClient

from app.core.env_config import env_model_reference, env_path, env_str

logger = logging.getLogger(__name__)

HELP_PORTAL_DIR = Path(__file__).resolve().parent
COLLECTION_NAME = env_str("QDRANT_COLLECTION_NAME", "help_portal_knowledge_with_url")
MODEL_PATH = env_model_reference(
    "EMBEDDING_MODEL_URL",
    HELP_PORTAL_DIR / "model" / "all-MiniLM-L6-v2",
)
QDRANT_PATH = str(
    env_path("QDRANT_URL", HELP_PORTAL_DIR / "qdrant_db")
)


class HelpPortalRetriever:

    def __init__(self):
        logger.info("Initializing HelpPortalRetriever with model path: %s and Qdrant path: %s", MODEL_PATH, QDRANT_PATH)

        self.model = SentenceTransformer(
            MODEL_PATH
        )

        self.client = QdrantClient(
            path=QDRANT_PATH
        )

    def search(
        self,
        query: str,
        limit: int = 5,
    ):
        logger.info("Searching help portal for query: %s with limit: %s", query, limit)

        query_vector = self.model.encode(
            query,
            normalize_embeddings=True,
        ).tolist()

        results = self.client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            limit=limit,
            with_payload=True,
        )

        output = []

        for hit in results.points:

            payload = hit.payload

            output.append(
                {
                    "score": round(hit.score, 4),
                    "page_name": payload.get("page_name"),
                    "document": payload.get("document"),
                    "section": payload.get("section"),
                    "subsection": payload.get("subsection"),
                    "content": payload.get("content"),
                    "url": payload.get("url")
                }
            )

        logger.info("Help portal search returned %s results for query: %s", len(output), query)
        return output

    def close(self):
        logger.info("Closing HelpPortalRetriever Qdrant client")
        self.client.close()

if __name__ == "__main__":

    retriever = HelpPortalRetriever()
    logging.basicConfig(level=logging.INFO)

    try:

        results = retriever.search(
            query= """
Description: No results on Archive Shipment Attachments when navigating to Archive Shipment Attachments through the side menu within Archive AWB Information.
Steps to Reproduce
1. Open an archived AWB from Archive AWB Information.
2. Select Archive Shipment Attachments from the side menu.
3. No files results 
4. When clicking on Retrieve we do see the files.
Actual Result
No files.
Expected Result
Displays all files.
Workaround
Clicking on Retrieve to see the actual files.
Which Environment?: Production
What product does this Incident relate to?:Unisys Cargo
What screen or transaction are you using?: 
Archive Shipment Attachments
What was the system response or error message?:NA
What is the AWB number?: 014-38758963
 
Subject: Archive Shipment Attachments - No files results
""",
            limit=30,
        )

        
        for item in results:
            print("\n" + "=" * 80)
            print("Score:", item["score"])
            print("Title:", item["page_name"])
            # print("Document:", item["document"])
            # print("Section:", item["section"])
            # print("Content:", item["content"])
            print("URL:", item['url'])


    finally:

        retriever.close()