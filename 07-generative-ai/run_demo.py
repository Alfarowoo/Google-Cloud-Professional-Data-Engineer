#!/usr/bin/env python3
"""
Enterprise RAG Platform — Interactive Demo

Demonstrates the full RAG pipeline:
1. Load documents from a directory
2. Process and chunk documents
3. Index embeddings in vector store
4. Interactive Q&A with citations

Usage:
    python run_demo.py --docs data/sample_documents/
    python run_demo.py --docs data/sample_documents/ --chunk-strategy hybrid
    python run_demo.py --docs data/sample_documents/ --query "What was our revenue?"
"""

import os
import sys
import argparse
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from rag.run_pipeline import RAGPipeline


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Enterprise RAG Platform - Interactive Demo",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --docs data/sample_documents/
  %(prog)s --docs data/sample_documents/ --query "What was revenue in 2024?"
  %(prog)s --docs data/sample_documents/ --chunk-strategy recursive --no-security
        """,
    )

    parser.add_argument(
        "--docs",
        type=str,
        default="data/sample_documents",
        help="Path to directory containing documents to index (default: data/sample_documents)",
    )
    parser.add_argument(
        "--query", "-q",
        type=str,
        default=None,
        help="Single query to run (skip interactive mode)",
    )
    parser.add_argument(
        "--template", "-t",
        type=str,
        default="qa",
        choices=["qa", "summarize", "compare", "analytical", "sql"],
        help="Prompt template to use (default: qa)",
    )
    parser.add_argument(
        "--chunk-strategy",
        type=str,
        default="hybrid",
        choices=["fixed", "semantic", "recursive", "hybrid"],
        help="Chunking strategy (default: hybrid)",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=512,
        help="Target chunk size in estimated tokens (default: 512)",
    )
    parser.add_argument(
        "--chunk-overlap",
        type=int,
        default=128,
        help="Chunk overlap in estimated tokens (default: 128)",
    )
    parser.add_argument(
        "--embedding-model",
        type=str,
        default="all-MiniLM-L6-v2",
        help="Sentence Transformers model (default: all-MiniLM-L6-v2)",
    )
    parser.add_argument(
        "--no-security",
        action="store_true",
        help="Disable security filters",
    )
    parser.add_argument(
        "--no-reranking",
        action="store_true",
        help="Disable cross-encoder reranking",
    )
    parser.add_argument(
        "--no-hybrid",
        action="store_true",
        help="Disable hybrid search (semantic only)",
    )
    parser.add_argument(
        "--vector-db",
        type=str,
        default="./chroma_db",
        help="Path for ChromaDB persistence (default: ./chroma_db)",
    )
    parser.add_argument(
        "--reset-index",
        action="store_true",
        help="Clear existing vector store before indexing",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        default=True,
        help="Show detailed progress output",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Minimal output",
    )

    return parser.parse_args()


def print_banner():
    """Print the demo banner."""
    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║     Enterprise RAG Platform — Interactive Demo         ║")
    print("║  Document AI -> Vector Search -> LLM Generation        ║")
    print("║  Architecture: Document AI -> Vertex AI Search -> AI   ║")
    print("║  Local: PyMuPDF -> ChromaDB -> Sentence Transformers   ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()


def print_citation_info():
    print("ℹ️  Commands:")
    print("   /help       - Show help")
    print("   /stats      - Show pipeline statistics")
    print("   /template   - Switch prompt template")
    print("   exit/quit   - Exit")
    print()


def main():
    """Run the RAG demo."""
    args = parse_args()
    verbose = args.verbose and not args.quiet

    print_banner()

    # Resolve document path
    docs_path = Path(args.docs)
    if not docs_path.exists():
        # Try relative to project root
        alt_path = Path(__file__).resolve().parent / args.docs
        if alt_path.exists():
            docs_path = alt_path
        else:
            print(f"❌ Documents path not found: {args.docs}")
            sys.exit(1)

    # Initialize pipeline
    if verbose:
        print("🚀 Initializing RAG Pipeline...")
        print(f"   Chunk strategy: {args.chunk_strategy}")
        print(f"   Chunk size: {args.chunk_size}, Overlap: {args.chunk_overlap}")
        print(f"   Embedding model: {args.embedding_model}")
        print(f"   Security: {'ON' if not args.no_security else 'OFF'}")
        print(f"   Reranking: {'ON' if not args.no_reranking else 'OFF'}")
        print(f"   Hybrid search: {'ON' if not args.no_hybrid else 'OFF'}")
        print()

    pipeline = RAGPipeline(
        chunk_strategy=args.chunk_strategy,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
        embedding_model=args.embedding_model,
        vector_store_path=args.vector_db,
        collection_name="rag_demo",
        use_reranking=not args.no_reranking,
        use_hybrid_search=not args.no_hybrid,
        security_enabled=not args.no_security,
        verbose=verbose,
    )

    # Clear index if requested
    if args.reset_index:
        if verbose:
            print("🗑️  Clearing existing index...")
        pipeline.clear_index()

    # Load documents
    if verbose:
        print(f"📂 Loading documents from: {docs_path}")
    num_docs = pipeline.load_documents(str(docs_path))

    if num_docs == 0:
        print("❌ No documents found to index.")
        print(f"   Place markdown (.md) or text (.txt) files in: {docs_path}")
        sys.exit(1)

    # Index documents
    if verbose:
        print(f"\n📊 Indexing {num_docs} documents...")
    num_indexed = pipeline.index_documents()

    if num_indexed == 0:
        print("❌ No chunks were indexed. Check document content.")
        sys.exit(1)

    # Print pipeline stats
    stats = pipeline.get_pipeline_stats()
    if verbose:
        print(f"\n✅ Pipeline ready!")
        print(f"   Documents loaded: {stats['documents_loaded']}")
        print(f"   Chunks indexed: {stats['vector_store_size']}")
        print(f"   Embedding dimension: {stats['embedding_dimension']}")
        print(f"   Chunk strategy: {stats['chunk_strategy']}")
        print()

    # Single query mode
    if args.query:
        print(f"\n🔍 Query: {args.query}")
        print("-" * 60)

        result = pipeline.query(args.query, template=args.template)

        if result.get("error"):
            print(f"❌ {result['message']}")
        else:
            print(f"\n💡 Answer: {result['answer']}")
            if result["citations"]:
                print(f"\n📚 Citations:")
                for i, citation in enumerate(result["citations"], 1):
                    source = citation.get("source_file", "Unknown")
                    snippet = citation.get("text_snippet", "")[:100]
                    print(f"   [{i}] {source}: \"{snippet}...\"")
            print(f"\n📊 Confidence: {result['confidence']:.0%}")
            print(f"   Documents retrieved: {result['num_docs_retrieved']}")
            print(f"   Citations: {result['num_citations']}")
        return

    # Interactive chat mode
    print_citation_info()
    pipeline.chat()


if __name__ == "__main__":
    main()
