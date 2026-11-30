# 0007: LangChain implements components, behind our interfaces

**Status:** Accepted, 23 Nov 2026

Supersedes the framework recommendation in [rag-pipeline-options.md](../../decisions/rag-pipeline-options.md) (section 2g), which chose plain Python and the OpenAI SDK.

## Context

Every pipeline component already sits behind a `Protocol` with an offline fake (design rule R1). The components LangChain could provide are all still stand-ins, so choosing it now means rewriting nothing.

The earlier recommendation was right that a framework doesn't replace the custom parts: dating, checks, source records and the citation validator. But model calls, prompts, structured output, retries and text splitting are common problems that LangChain solves and many engineers already know.

Options considered:

- **Plain Python and the OpenAI SDK.** The fewest dependencies, but we write and maintain the splitting, prompt and structured-output code.
- **LangChain inside our interfaces.** Each piece is one implementation of a `Protocol`, so it can be swapped like any other.
- **LangChain's classes instead of our interfaces.** Less of our own code, but its document and retriever types would spread through the pipeline, and existing stages and tests would be reworked.

## Decision

- **LangChain is used inside implementations only.** Its types never appear in a `Protocol` or in `models.py`. Implementations are still chosen in `brief/cli.py`.
- **What uses it:**

| Component | Implementation |
|---|---|
| Chunker | `langchain-text-splitters`, plus our title and 15-chunk cap |
| Embedder | `OpenAIEmbeddings` |
| Enricher, direct calls | `ChatOpenAI` with structured output |
| Generate's LLM steps | `ChatOpenAI` with structured output |
| Enricher, Batch API | The OpenAI SDK: `langchain-openai` doesn't wrap the Batch API |
| Writing to Qdrant | `qdrant-client`: LangChain's store embeds text as it saves, and we embed first, then call `replace_source` |
| Searching Qdrant | `qdrant-client`, behind `VectorStore.search`: our filters are Qdrant's own, and LangChain's store would embed the query again. Decided with the stores (MIC-32) |
| Cleaning, dating, checks, source records, citation validator | Our own code |

- **The enricher takes one source,** and the pipeline calls it from a few threads at once for a bounded group of sources, so calls run in parallel under a limit. The embedder takes a group of texts. The Batch API takes hours, so it needs separate submit and collect steps (MIC-43), and may need an interface that takes a group.
- **LangSmith tracing is forced off in `brief`.** Traces would send prompts and user profiles to another service. An explicit setting may turn it on for sample data only.
- **Every LLM call sets `store=False`,** because the Responses API otherwise stores responses. OpenAI may still keep its own abuse-monitoring logs for a limited time, and Batch API files stay until deleted.
- **Only the focused packages** (`langchain-core`, `langchain-openai`, `langchain-text-splitters`) are added, with pinned ranges, and each when its stage is built. LangGraph is left out: Index is a fixed sequence of steps.

## Assumptions

Checked on 23 Nov 2026 with `langchain-core` 1.8.4, `langchain-openai` 1.8.5 and `langchain-text-splitters` 1.1.3 on Python 3.14, against a local fake OpenAI server. No real API call was made.

- **API:** `use_responses_api=True` is set. Without it the test call went to Chat Completions.
- **LLM output and tokens:** structured output uses a strict schema. `include_raw=True` returns the parsed result and the token counts that I11 logs.
- **Embedding tokens** are counted with `tiktoken`, because `OpenAIEmbeddings` discards the usage the API returns. If billed counts are needed, the SDK replaces it behind `Embedder`.
- **Retries:** LangChain's default retries happen within a run, and MIC-35's across runs. A failing call sends 3 requests, so a source that fails 3 runs may send 9 at that stage.
- **Offline tests:** `tiktoken` downloads its encoding on first use. The chunker takes its token counter as an argument and tests pass a fake. Production images need the encoding cached.
- **Headings:** the Markdown splitter drops headings from the chunk text unless `strip_headers=False`.
- **Providers:** OpenAI only for now, as the brief requires.

Real model quality, real cost, and the full test suite with LangChain installed are not checked yet.

## Consequences

- Less code to write and maintain, and a different provider is mostly a different LangChain class.
- More dependencies, and their API changes reach us. They stay contained in the implementations.
- A boundary test comes with the first LangChain dependency: no LangChain import in `models.py`. Design review (R1) checks the interfaces.
- An `Enricher` must be safe to call from several threads at once. It was first going to take a group of sources: one source at a time kept the interface as it was.
