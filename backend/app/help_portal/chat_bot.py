from __future__ import annotations

from typing import Any

from app.help_portal.retriever import HelpPortalRetriever

from langchain_google_genai import ChatGoogleGenerativeAI


class RAGChatService:

    def __init__(self):

        self.retriever = HelpPortalRetriever()

        self.llm = ChatGoogleGenerativeAI(
            model="gemini-3.6-flash",
            temperature=0.2,
        )

    def _build_context(
        self,
        retrieved_docs: list[dict],
    ) -> str:

        if not retrieved_docs:
            return "No relevant documentation found."

        context = ""

        for index, doc in enumerate(
            retrieved_docs,
            start=1,
        ):

            context += f"""
Document {index}

Title:
{doc.get("title", "")}

Document:
{doc.get("document", "")}

Section:
{doc.get("section", "")}

Subsection:
{doc.get("subsection", "")}

Content:
{doc.get("content", "")}

==================================================
"""

        return context

    def chat(
        self,
        query: str,
        top_k: int = 5,
    ) -> dict[str, Any]:

        retrieved_docs = self.retriever.search(
            query=query,
            limit=top_k,
        )

        context = self._build_context(
            retrieved_docs,
        )

        prompt = f"""
You are a senior cargo application support engineer.

Use only the retrieved documentation.

Tasks:

1. Answer the question.
2. Mention relevant modules.
3. Mention relevant processing steps.
4. Mention any validations or dependencies.
5. If documentation is insufficient, state that clearly.

Documentation:

{context}

Question:

{query}
"""

        response = self.llm.invoke(
            prompt
        )

        return {
            "query": query,
            "answer": response.content,
            "retrieved_documents": retrieved_docs,
        }

    def close(self):

        self.retriever.close()

if __name__ == "__main__":

    chat = RAGChatService()
    message = ''
    try:
        while message != 'q':
            message = input('You: ')
            if message == 'q': 
                print("Exit the chat bot.")
                break
            result = chat.chat(
                message
            )

            print("AI: ")
            print(result["answer"][0].get('text'))

            print("\nRETRIEVED DOCUMENTS\n")

            for doc in result["retrieved_documents"]:

                print(
                    f"{doc.get('title')} | "
                    f"{doc.get('section')}"
                )

    finally:

        chat.close()