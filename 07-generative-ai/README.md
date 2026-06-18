# Enterprise RAG Platform

**Retrieval-Augmented Generation for Business Document Analysis**

A production-grade RAG platform that enables natural language querying of business documents. Built with a cloud-native architecture that mirrors Google Cloud's enterprise AI stack — Document AI, Vertex AI Vector Search, and Vertex AI Text Generation — but runs 100% locally using open-source alternatives.

---

## Architecture

```
                          ┌──────────────────┐
                          │   Documents      │
                          │  (PDF, MD, TXT)  │
                          └────────┬─────────┘
                                   │
                          ┌────────▼─────────┐
                          │  Document AI     │ ← PyMuPDF / pdfplumber
                          │  (PDF Parser)    │
                          └────────┬─────────┘
                                   │
                          ┌────────▼─────────┐
                          │    Chunking      │ ← Hybrid / Semantic / Fixed / Recursive
                          │  + Metadata Ext  │
                          └────────┬─────────┘
                                   │
                          ┌────────▼─────────┐
                          │   Embeddings     │ ← Sentence Transformers (all-MiniLM-L6-v2)
                          │  + Normalization │
                          └────────┬─────────┘
                                   │
                          ┌────────▼─────────┐
                          │   Vector Store   │ ← ChromaDB (↔ Vertex AI Vector Search)
                          │   + Indexing     │
                          └────────┬─────────┘
                                   │
              ┌────────────────────┼────────────────────┐
              │                    │                    │
              ▼                    ▼                    ▼
        ┌───────────┐      ┌───────────┐      ┌──────────────┐
        │  Query    │      │ Semantic  │      │   Keyword    │
        │ Expansion │      │ Retrieval │      │   BM25       │
        └───────────┘      └─────┬─────┘      └──────┬───────┘
                                 │                   │
                          ┌──────▼───────────────────▼───────┐
                          │      Reciprocal Rank Fusion      │
                          │      + Cross-Encoder Rerank      │
                          └──────────────┬───────────────────┘
                                         │
                          ┌──────────────▼───────────────────┐
                          │      Context Assembly            │
                          │      + Window Management         │
                          └──────────────┬───────────────────┘
                                         │
                          ┌──────────────▼───────────────────┐
                          │      LLM Generation              │ ← HuggingFace / Template
                          │      + Citation Tracking         │
                          └──────────────┬───────────────────┘
                                         │
                          ┌──────────────▼───────────────────┐
                          │      Response + Citations        │
                          │      + Security Filters          │
                          └──────────────────────────────────┘
```

### GCP Analogy

| This Project | Google Cloud Equivalent |
|---|---|
| PyMuPDF / pdfplumber | Document AI (OCR & parsing) |
| Sentence Transformers | Vertex AI Embeddings API |
| ChromaDB | Vertex AI Vector Search |
| HuggingFace Transformers | Vertex AI Text Generation / Gemini |
| ChromaDB text search | BigQuery search / Elasticsearch |
| Security filters | DLP API / Guardrails |
| RAG Evaluation | Vertex AI Gen AI Evaluation Service |

---

## Features

### Document Processing
- **PDF parsing** with PyMuPDF (local alternative to Document AI)
- **Text extraction** with structure preservation (page markers, sections)
- **Metadata extraction** — title, date, author, page count, section headers
- **Multi-format support** — PDF, Markdown, TXT, CSV, JSON, XML, HTML

### Chunking Strategies
| Strategy | Description | Best For |
|---|---|---|
| **FixedSize** | Token-based with configurable overlap | Simple/uniform splitting |
| **Semantic** | Respects paragraph and section boundaries | Well-structured documents |
| **Recursive** | Falls back section → paragraph → sentence | Variable-length content |
| **Hybrid** | Semantic boundaries + size constraints | Production systems |

### Embeddings
- **Sentence Transformers** (all-MiniLM-L6-v2) for local embedding
- **Batch processing** with configurable batch size
- **Embedding normalization** (L2 unit vectors)
- **Disk-based caching** to avoid redundant computation

### Vector Store
- **ChromaDB** as local vector store (↔ Vertex AI Vector Search)
- **CRUD operations** — add, update, delete, search
- **Multiple distance metrics** — cosine, L2, dot product
- **Hybrid search** — semantic + keyword (BM25 via RRF)
- **Metadata filtering** — filter by document source, date, category
- **Collection management** — create, list, delete collections

### Retrieval Pipeline
1. **Query expansion** — generates 3 query variations for better recall
2. **Hybrid retrieval** — combines semantic and keyword search
3. **Cross-encoder reranking** — more accurate relevance scoring
4. **Context window assembly** — highest relevance items prioritized
5. **Relevance scoring** — confidence and stats for each result

### Prompt Engineering
| Template | Purpose |
|---|---|
| `qa_prompt` | Standard Q&A with context-based answering |
| `summarize_prompt` | Document summarization |
| `compare_prompt` | Cross-document comparison |
| `analytical_prompt` | Data analysis and trends |
| `sql_prompt` | Natural language to BigQuery SQL |

### Security
- **PII detection** — email, phone, SSN, credit cards, IP addresses
- **Prompt injection detection** — system override, role-play, delimiter confusion
- **Content filtering** — offensive language, sensitive topics
- **Rate limiting** — per-user token bucket algorithm
- **Access control** — role-based permissions

### Evaluation
- **Retrieval metrics** — Recall@k, MRR, NDCG, MAP
- **Generation metrics** — ROUGE-1, ROUGE-2, ROUGE-L, BLEU, faithfulness
- **End-to-end evaluation** with ground truth data
- **A/B comparison** of different chunking/retrieval strategies

---

## Quick Start

### Prerequisites

- Python 3.10+
- pip

### Installation

```bash
# Clone or navigate to the project
cd 07-generative-ai

# Install minimal dependencies
pip install -r requirements.txt

# For local LLM generation (optional, ~3GB download)
pip install transformers torch accelerate
```

### Run with Sample Documents

```bash
# Index sample documents and start interactive Q&A
python run_demo.py --docs data/sample_documents/

# Single query mode
python run_demo.py --docs data/sample_documents/ --query "What was our revenue growth in 2024?"

# Use different chunking strategy
python run_demo.py --docs data/sample_documents/ --chunk-strategy semantic

# Disable security filters for testing
python run_demo.py --docs data/sample_documents/ --no-security

# Clear and re-index
python run_demo.py --docs data/sample_documents/ --reset-index
```

### Interactive Demo

```bash
$ python run_demo.py --docs data/sample_documents/

╔══════════════════════════════════════════════════════════╗
║     Enterprise RAG Platform — Interactive Demo         ║
║  Document AI -> Vector Search -> LLM Generation        ║
╚══════════════════════════════════════════════════════════╝

> Ask: What was our revenue growth in 2024?
>
> Answer: Based on the annual report, revenue grew 23.4% year-over-year,
> reaching $1.2 billion in fiscal year 2024. This growth was driven
> by strong performance in the cloud services division [1] and
> international expansion, particularly in the Asia-Pacific region
> which showed 45% growth [2].
>
>   Citations:
>     [1] annual_report_2024.md
>     [2] annual_report_2024.md
>
>   Confidence: 85% | Docs: 3 | Citations: 2

> Ask: What are the key risks mentioned?
>
> Answer: The annual report identifies four key risk factors [1]:
> 1. Competition from hyperscale cloud providers
> 2. Talent acquisition challenges for AI/ML engineers
> 3. Evolving data sovereignty regulations
> 4. Potential macroeconomic headwinds
```

---

## Project Structure

```
07-generative-ai/
├── rag/
│   ├── __init__.py              # Package init
│   ├── document_processor.py    # Document parsing & metadata extraction
│   ├── chunking_strategies.py   # Fixed, Semantic, Recursive, Hybrid chunkers
│   ├── retriever.py             # Query expansion, retrieval, reranking
│   ├── generator.py             # LLM generation, citation tracking
│   ├── evaluation.py            # RAG metrics (Recall, ROUGE, BLEU, etc.)
│   ├── security.py              # PII, injection, content, rate, access control
│   └── run_pipeline.py          # Orchestrator (pipeline coordinator)
├── embeddings/
│   ├── __init__.py              # Package init
│   ├── embedding_pipeline.py    # Sentence Transformers + caching
│   └── vector_store.py          # ChromaDB CRUD + hybrid search
├── prompts/
│   ├── __init__.py              # Package init
│   └── prompt_templates.py      # 5 prompt templates with citations
├── tests/
│   ├── test_chunking.py         # Chunking strategy tests
│   ├── test_embeddings.py       # Embedding pipeline tests
│   ├── test_retrieval.py        # Retrieval + evaluation tests
│   ├── test_pipeline.py         # Integration tests
│   └── test_security.py         # Security pattern tests
├── data/
│   └── sample_documents/
│       ├── annual_report_2024.md       # Fictional annual report
│       ├── product_roadmap.md          # Product strategy document
│       ├── data_governance_policy.md   # Data governance framework
│       └── marketing_strategy.md       # Marketing plan
├── run_demo.py                 # Interactive demo entry point
├── requirements.txt            # Python dependencies
└── README.md                   # This file
```

---

## Running Tests

```bash
# Run all tests
python -m pytest tests/ -v

# Run specific test files
python -m pytest tests/test_chunking.py -v
python -m pytest tests/test_security.py -v

# Run with coverage
python -m pytest tests/ --cov=rag --cov=embeddings --cov=prompts

# Run directly (no pytest needed)
python tests/test_chunking.py
python tests/test_security.py
python tests/test_retrieval.py
python tests/test_pipeline.py
```

---

## Usage Examples

### As a Library

```python
from rag.run_pipeline import RAGPipeline

# Initialize pipeline
pipeline = RAGPipeline(
    chunk_strategy="hybrid",
    embedding_model="all-MiniLM-L6-v2",
    vector_store_path="./chroma_db",
)

# Load and index documents
pipeline.load_documents("data/sample_documents/")
pipeline.index_documents()

# Query
result = pipeline.query("What was revenue growth?")

print(f"Answer: {result['answer']}")
print(f"Confidence: {result['confidence']:.0%}")

for citation in result["citations"]:
    print(f"  Source: {citation['source_file']}")
```

### Custom Chunking

```python
from rag.chunking_strategies import SemanticChunker, HybridChunker

# Semantic chunking
chunker = SemanticChunker(chunk_size=256, overlap=64)
chunks = chunker.chunk(document_text)

# Hybrid chunking with size constraints
hybrid = HybridChunker(chunk_size=512, overlap=128, max_chunk_size=1024)
chunks = hybrid.chunk(document_text, metadata={"source": "report.pdf"})
```

### Custom Security Configuration

```python
from rag.security import SecurityFilter

security = SecurityFilter(
    enable_pii=True,
    enable_injection=True,
    enable_content_filter=True,
    enable_rate_limit=True,
)

# Check a query
blocked, results = security.is_query_blocked(user_query)
if blocked:
    print(f"Query blocked: {security.get_block_reason(user_query)}")
```

### RAG Evaluation

```python
from rag.evaluation import RAGEvaluator, GroundTruth

evaluator = RAGEvaluator()

# Add ground truth data
evaluator.add_ground_truth(GroundTruth(
    query="What was revenue?",
    relevant_chunk_ids=["chunk-001", "chunk-002"],
    expected_answer="Revenue was $1.2B in 2024",
))

# Evaluate retrieval
def my_retriever(query):
    return ["chunk-001", "chunk-005"]  # Your retrieval function

report = evaluator.evaluate_retrieval(my_retriever)
print(f"Recall@5: {report.retrieval_metrics['recall@5']}")
print(f"MRR: {report.retrieval_metrics['mrr']}")
```

---

## GCP Production Mapping

To migrate from this local implementation to Google Cloud:

| Component | Local (This Project) | GCP Production |
|---|---|---|
| Document parsing | PyMuPDF / pdfplumber | Document AI (OCR + layout parser) |
| Embeddings | Sentence Transformers | Vertex AI text-embedding-004 |
| Vector store | ChromaDB | Vertex AI Vector Search |
| LLM | HuggingFace Transformers | Vertex AI Gemini / text-bison |
| Hybrid search | ChromaDB + RRF | Vertex AI Search + BigQuery |
| Security | Built-in filters | DLP API + Security Command Center |
| Evaluation | Built-in metrics | Vertex AI Gen AI Evaluation Service |
| Monitoring | Local logging | Cloud Logging + Cloud Monitoring |

---

## License

This project is for educational and portfolio purposes as part of the Google Cloud Professional Data Engineer certification preparation.

---

*Built with open-source components. No API keys required.*
