# """Help Portal support utilities for the Jira Analysis Agent."""

# # from app.help_portal.chunker import (
# #     chunk_knowledge_base,
# #     chunk_text,
# #     save_chunks_json,
# # )
# from app.help_portal.crawler import (
#     HelpPortalCrawler,
#     crawl_from_help_page,
#     crawl_help_portal,
#     expand_main_urls_to_sub_urls,
#     filter_help_urls,
#     normalize_help_page_url,
#     resolve_popup_page,
#     save_urls_json,
# )
# from app.help_portal.embeddings import (
#     DEFAULT_EMBEDDING_MODEL,
#     embed_chunks,
#     load_embedding_model,
#     save_embeddings_json,
# )
# from app.help_portal.extractor import (
#     build_knowledge_base,
#     extract_page_content,
#     fetch_help_url,
#     save_knowledge_base_json,
# )
# from app.help_portal.qdrant import (
#     DEFAULT_COLLECTION_NAME,
#     DEFAULT_QDRANT_PATH,
#     DEFAULT_QDRANT_URL,
#     DEFAULT_VECTOR_SIZE,
#     ensure_collection,
#     get_client,
#     index_chunks,
#     search_chunks,
# )
# from app.help_portal.retriever import (
#     DEFAULT_RETRIEVAL_LIMIT,
#     build_retrieval_query,
#     retrieve_help_context,
# )

# __all__ = [
#     "HelpPortalCrawler",
#     "crawl_from_help_page",
#     "crawl_help_portal",
#     "filter_help_urls",
#     "normalize_help_page_url",
#     "resolve_popup_page",
#     "expand_main_urls_to_sub_urls",
#     "save_urls_json",
#     "build_knowledge_base",
#     "extract_page_content",
#     "fetch_help_url",
#     "save_knowledge_base_json",
#     "chunk_text",
#     "chunk_knowledge_base",
#     "save_chunks_json",
#     "DEFAULT_EMBEDDING_MODEL",
#     "load_embedding_model",
#     "embed_chunks",
#     "save_embeddings_json",
#     "DEFAULT_QDRANT_URL",
#     "DEFAULT_QDRANT_PATH",
#     "DEFAULT_COLLECTION_NAME",
#     "DEFAULT_VECTOR_SIZE",
#     "get_client",
#     "ensure_collection",
#     "index_chunks",
#     "search_chunks",
#     "DEFAULT_RETRIEVAL_LIMIT",
#     "build_retrieval_query",
#     "retrieve_help_context",
# ]
