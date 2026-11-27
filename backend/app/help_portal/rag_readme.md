## RAG system we built so far — explained simply
### Think of this as “adding memory” to the Jira Analysis Agent.

Before this, the agent was doing this:

Jira ticket enters
Gemini reads only that Jira text
Gemini gives an analysis report
That works, but the problem was:

the LLM only sees the ticket
it does not know how the product actually works
so the answer can become too generic
So we added a RAG layer around it.

1) Help Portal becomes the knowledge source
The source of truth is the Help Portal documentation, not the Jira ticket alone.

This documentation is:

static
stored as HTML pages
function-specific pages
the real product behavior reference
This is the official app knowledge that Gemini should use before writing the report.

2) Crawl the Help Portal
We first log in to the Help Portal and crawl all the HTML pages.

This creates a list of URLs like:

/WebHelp/Page_Details/Inbound/Check_In_By_ULD/Check_In_By_ULD_Introduction.htm
/WebHelp/Page_Details/Inbound/Inbound_Flight_Inventory/Inbound_Flight_Inventory_Introduction.htm
This is done in crawler.py.

3) Extract content from each page
Then for each HTML page, we parse it and extract:

title
main text content
remove unnecessary script/style noise
This creates records like:

url
title
content
This is done in extractor.py.

4) Chunk the content
The content is usually long, so we split it into smaller chunks with overlap.

Example:

chunk size = 1000
overlap = 100
This makes retrieval easier and more precise.

This is done in chunker.py.

5) Convert chunks into vectors
Each chunk is converted into embeddings using a local model:

BAAI/bge-base-en-v1.5
This is done in embeddings.py.

Why local embeddings?

no Gemini embedding API
no paid embedding service
works on your own machine
6) Store them in Qdrant
The embedding vectors are saved in Qdrant so they can be searched semantically.

We store:

chunk_id
title
source_url
content
embedding
This is done in qdrant.py.

7) Search relevant docs for a Jira ticket
When a Jira ticket arrives, we build a search query from:

Summary
Description
Comments
Then:

convert the query into embedding
search Qdrant for the closest matching Help Portal chunks
get the best few relevant chunks
This is done in retriever.py.

8) Pass docs into the Jira analysis agent
Now the Jira Analysis Agent does not just look at Jira text.

It does:

Jira data
top relevant Help Portal docs
both go into the Gemini prompt
This means Gemini can say:

“This is related to the Check In By ULD feature according to the docs.”
“The expected behavior matches the product specification.”
“This is likely caused by a workflow mismatch.”
That gives us grounded analysis instead of generic guesswork.

This integration is in jira_analysis.py.

