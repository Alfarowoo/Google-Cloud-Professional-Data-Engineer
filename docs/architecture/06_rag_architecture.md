# RAG Architecture — Retrieval-Augmented Generation

> **Document**: 06_rag_architecture.md
> **Purpose**: Enterprise RAG system on Google Cloud — document processing, vector embeddings, retrieval, LLM integration, and security.

---

## A. RAG Pipeline — End to End

```mermaid
flowchart LR
    subgraph DocumentSources["Document Sources"]
        PDF[PDF / Invoices]
        DOCX[DOCX / Reports]
        HTML[Web Pages]
        DB[(SQL DB\nStructured data)]
    end

    subgraph Processing["Document Processing"]
        DOCAI[Document AI\nOCR & parsing]
        CHUNK[Chunking Strategy\nFixed size + overlap\nSemantic splitting]
        CLEAN[Cleaning\nRemove PII\nNormalize text]
    end

    subgraph Embeddings["Embedding Pipeline"]
        EMB[Vertex AI\nText Embeddings\n(textembedding-gecko)]
        VS[Vector Search\nIndex]
        METADATA[Metadata Store\nBigQuery]
    end

    subgraph Retrieval["Retrieval"]
        QUERY[User Query]
        Q_EMB[Query Embedding]
        SEARCH[Vector Search\nANN lookup]
        HYBRID[Hybrid Search\nVector + Keyword]
        RERANK[Re-ranking\nReciprocal Rank Fusion]
    end

    subgraph Generation["Generation"]
        CONTEXT[Context Assembly\nTop-k retrieved chunks]
        LLM[Vertex AI\nGemini / Claude]
        RESPONSE[Generated Response]
        CITATION[Citation Tracking\nSource documents]
    end

    subgraph SecurityRAG["Security"]
        PII_REDACT[PII Redaction\nDLP API]
        INJECT[Prompt Injection\nDetection]
        FILTER[Content Filtering\nSafety attributes]
    end

    PDF --> DOCAI
    DOCX --> DOCAI
    HTML --> DOCAI
    DB --> CHUNK

    DOCAI --> CHUNK
    CHUNK --> CLEAN
    CLEAN --> EMB
    EMB --> VS
    CLEAN --> METADATA

    QUERY --> Q_EMB
    Q_EMB --> SEARCH
    SEARCH --> HYBRID
    HYBRID --> RERANK

    RERANK --> CONTEXT
    CONTEXT --> LLM
    LLM --> RESPONSE
    RESPONSE --> CITATION

    CLEAN -.-> PII_REDACT
    QUERY -.-> INJECT
    LLM -.-> FILTER
    RESPONSE -.-> CITATION

    style DocumentSources fill:#f5f5f5,color:#000,stroke:#666
    style Processing fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Embeddings fill:#fce4ec,color:#000,stroke:#ea4335
    style Retrieval fill:#fff3e0,color:#000,stroke:#fbbc04
    style Generation fill:#e8f5e9,color:#000,stroke:#34a853
    style SecurityRAG fill:#f3e5f5,color:#000,stroke:#a142f4
```

### RAG Architecture — Key Decisions

| Decision | Rationale |
|----------|-----------|
| **Document AI for document parsing** | Enterprise-grade OCR; handles invoices, forms, tables natively |
| **Text Embeddings Gecko** | 768-dim embeddings — optimal balance of quality and cost |
| **Vector Search (ANN)** | Scalable Approximate Nearest Neighbor; handles billions of vectors |
| **Hybrid search (vector + keyword)** | Semantic + lexical: vector handles synonyms, keyword handles exact matches |
| **Reciprocal Rank Fusion** | Combines multiple retrieval signals without tuning weights |
| **DLP API for PII redaction** | Redacts PII before embedding — sensitive data never enters the vector index |

---

## B. Document AI Integration

```mermaid
flowchart LR
    subgraph Ingest["Document Ingestion"]
        GCS_B_IN[GCS Bucket\n/uploads/]
        CF_TRIG[Cloud Function\nNew file trigger]
    end

    subgraph DocAI["Document AI Processing"]
        PROC[Document AI\nProcessor]
        LAYOUT[Layout Parser\nTables, headers, paragraphs]
        ENTITY[Entity Extraction\nInvoice fields, forms]
        OCR[OCR Engine\nHandwritten + printed text]
    end

    subgraph Output["Output"]
        RAW_TEXT[Raw Text\n+ Layout metadata]
        STRUCT[Structured JSON]
        ERR_BUCKET[Dead Letter Bucket\nLow-confidence docs]
    end

    GCS_B_IN -->|"EventArc\nCloud Storage trigger"| CF_TRIG
    CF_TRIG -->|"Submit for processing"| PROC

    PROC --> LAYOUT
    PROC --> ENTITY
    PROC --> OCR

    LAYOUT --> RAW_TEXT
    ENTITY --> STRUCT
    OCR --> RAW_TEXT

    RAW_TEXT -->|"Confidence > 0.9"| CHUNK_PIPELINE[Chunking & Embeddings]
    RAW_TEXT -->|"Confidence < 0.9"| ERR_BUCKET

    style Ingest fill:#f5f5f5,color:#000,stroke:#666
    style DocAI fill:#e8f0fe,color:#000,stroke:#1a73e8
    style Output fill:#e8f5e9,color:#000,stroke:#34a853
```

### Document AI — Processor Types

| Processor | Use Case | Document Types | Accuracy |
|-----------|----------|---------------|----------|
| **OCR Processor** | General text extraction | Scanned PDFs, images | 99.5%+ (printed) |
| **Layout Parser** | Tabular data, invoices | Invoices, receipts, forms | 97%+ |
| **Custom Extractor** | Domain-specific entities | Legal contracts, medical records | 95%+ (trained) |

---

## C. Chunking Strategy

```mermaid
flowchart TB
    subgraph Approaches["Chunking Approaches"]
        FIXED[Fixed-size\n512 tokens\n128 overlap]
        SEMANTIC[Semantic\nSentence boundaries\nParagraph-level]
        RECURSIVE[Recursive\nSplit on headers --> paragraphs --> sentences]
    end

    subgraph Tradeoffs["Tradeoffs"]
        FIXED_T["Simple, deterministic\nMay split mid-sentence\nLoses context"]
        SEMANTIC_T["Natural boundaries\nBetter retrieval quality\nVariable chunk sizes"]
        RECURSIVE_T["Best for nested docs\nStructured preservation\nMore processing"]
    end

    subgraph Selected["Selected: Recursive with overlap"]
        STRATEGY["Strategy:\n1. Split on headers (##, ###)\n2. Split on paragraphs\n3. Split on sentences\n4. Fallback to fixed-size\n\nChunk: 1,024 tokens\nOverlap: 128 tokens"]
    end

    Approaches --> Selected
    Selected --> Tradeoffs

    style Approaches fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Tradeoffs fill:#f5f5f5,color:#000,stroke:#666
    style Selected fill:#c8e6c9,color:#000,stroke:#2e7d32
```

### Chunking Metadata

Each chunk stores the following metadata in BigQuery + Vector Search:

| Field | Example | Purpose |
|-------|---------|---------|
| `chunk_id` | `doc-42-chunk-3` | Unique identifier |
| `document_id` | `invoice-2024-001.pdf` | Source document reference |
| `page_number` | 5 | Page origin for citation |
| `header_path` | `Section 3 > Subsection 3.2` | Document structure path |
| `chunk_index` | 3 | Position in document |
| `token_count` | 987 | Size for context window planning |
| `embedding_model` | `textembedding-gecko@003` | Model version for reproducibility |

---

## D. Vector Search Index

```mermaid
flowchart TB
    subgraph IndexBuild["Index Build Pipeline"]
        EMBEDDINGS[Generate Embeddings\nBatch job]
        INDEX_CONFIG[Index Config\nAlgorithm: tree-AH\nDimensions: 768\nNeighbors: 150]
        BUILD[Build Index\nMatching Engine]
        DEPLOY_INDEX[Deploy Index\nEndpoint: rag-index]
    end

    subgraph Query["Query Flow"]
        Q_VEC[Query Vector\n768 dims]
        SEARCH_VS[Vector Search\nANN search]
        RESULT[Top-k results\n+ Distance scores]
    end

    EMBEDDINGS --> INDEX_CONFIG
    INDEX_CONFIG --> BUILD
    BUILD --> DEPLOY_INDEX

    Q_VEC --> SEARCH_VS
    SEARCH_VS --> RESULT
    DEPLOY_INDEX -.->|serves| SEARCH_VS

    style IndexBuild fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Query fill:#fff3e0,color:#000,stroke:#fbbc04
```

### Vector Search Configuration

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| **Algorithm** | tree-AH (ScANN) | Balanced recall and latency for production |
| **Dimensions** | 768 | Matches textembedding-gecko output |
| **Neighbors to find** | 150 | Top-k retrieval with room for re-ranking |
| **Search type** | Approximate (ANN) | Sub-10ms latency at scale |
| **Distance metric** | Dot product | Optimized for cosine similarity (normalized embeddings) |
| **Update method** | Streaming insert | New documents indexed within 30 seconds |

---

## E. Retrieval Strategy

```mermaid
flowchart LR
    subgraph QueryRet["Query Processing"]
        Q_IN[User Question]
        Q_EXPAND[Query Expansion\nGenerate 3 variants]
    end

    subgraph RetrievalChannels["Retrieval Channels"]
        VS_RET[Vector Search\nTop 50 semantic]
        BM25[BM25 Keyword\nTop 20 exact match]
    end

    subgraph Fusion["Fusion"]
        RRF[Reciprocal Rank Fusion\nCombine scores\nDeduplicate]
        SCORE[Score Normalization\n0.0 - 1.0]
    end

    subgraph Final["Final Context"]
        TOP_K[Top 10 passages\nMax 4,096 tokens]
        CITE[Citation Metadata\nPer passage]
    end

    Q_IN --> Q_EXPAND
    Q_EXPAND --> VS_RET
    Q_EXPAND --> BM25

    VS_RET --> RRF
    BM25 --> RRF
    RRF --> SCORE
    SCORE --> TOP_K
    SCORE --> CITE

    style QueryRet fill:#f5f5f5,color:#000,stroke:#666
    style RetrievalChannels fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Fusion fill:#fff3e0,color:#000,stroke:#fbbc04
    style Final fill:#e8f5e9,color:#000,stroke:#34a853
```

### Retrieval Parameters

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| k (vector search) | 50 | Wide net for semantic matches |
| k (BM25) | 20 | High-precision keyword matches |
| k (final) | 10 | Context window limit + LLM attention span |
| Max tokens | 4,096 | Gemini 1.5 context includes large history; 4K is a safe retrieval budget |
| RRF constant k | 60 | Standard RRF parameter for balanced fusion |

---

## F. Security Patterns

```mermaid
flowchart TB
    subgraph InputSec["Input Security"]
        Q_SANITIZE[Query Sanitization\nInput validation & length limit]
        INJECT_DET[Prompt Injection Detection\nPattern matching + classifier]
        RATE_LIMIT[Rate Limiting\n10 req/sec per user]
    end

    subgraph DataSec["Data Security"]
        PII_SCAN[PII Detection\nDLP API scan before embedding]
        PII_REDACT_SEC[PII Redaction\nReplace with [REDACTED]]
        ACCESS_CHECK[Access Control\nDoc-level ACL check]
    end

    subgraph OutputSec["Output Security"]
        FILTER_SEC[Content Filtering\nSafety categories\nToxicity, harassment]
        CITATION_SEC[Citation Requirement\nAll claims must cite sources]
        AUDIT_SEC[Audit Log\nQuery + Response + Source IDs]
    end

    InputSec -->|"Passes checks"| DataSec
    DataSec -->|"Authorized"| ProcessingPipe[Processing & Retrieval]
    ProcessingPipe --> OutputSec

    style InputSec fill:#fce4ec,color:#000,stroke:#c62828
    style DataSec fill:#fff3e0,color:#000,stroke:#e65100
    style OutputSec fill:#f3e5f5,color:#000,stroke:#6a1b9a
```

### Security Controls — RAG-Specific

| Threat | Mitigation | Implementation |
|--------|-----------|---------------|
| **PII in documents** | DLP API pre-processing | Scans documents before chunking; redacts PII with `[REDACTED]` |
| **PII in queries** | DLP API inspection on write | Queries logged without PII |
| **Prompt injection** | Input validation + classifier | Regex patterns + Vertex AI Safety Attributes |
| **Unauthorized document access** | Document-level ACL | BigQuery row-level security on metadata |
| **Hallucination / false info** | Citation requirement | Model must cite source chunk IDs; responses without citations are flagged |
| **Data exfiltration** | VPC-SC perimeter | RAG processing inside VPC-SC; responses filtered |
| **Model toxicity** | Safety attributes | Vertex AI Safety Settings at SAFETY_SETTING.BLOCK_MEDIUM |

---

## G. Cost Estimate

| Component | Volume | Monthly Cost |
|-----------|--------|-------------|
| **Document AI** | 10,000 pages | ~$150 |
| **Embeddings (Gecko)** | 100K chunks | ~$5 |
| **Vector Search** | 100K vectors, 1 replica | ~$300 |
| **Vertex AI LLM (Gemini 1.5)** | 50K queries/mo, 4K context | ~$200 |
| **BigQuery metadata** | 10 GB storage | ~$0.20 |
| **Total** | — | **~$655/mo** |

---

> **Next**: [07_security.md](./07_security.md) — Security Architecture
