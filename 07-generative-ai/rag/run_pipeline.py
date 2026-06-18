"""
End-to-End RAG Pipeline

Orchestrates the complete RAG workflow:
1. Load documents from directory
2. Process and chunk
3. Generate embeddings and index
4. Interactive query interface
5. Response with citations

This is the main entry point for the RAG system.
"""

import os
import sys
from pathlib import Path
from typing import List, Optional, Dict, Any, Callable

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag.document_processor import DocumentProcessor, ProcessedDocument
from rag.chunking_strategies import Chunk
from rag.retriever import Retriever, RetrievedDocument
from rag.generator import Generator, GeneratedResponse
from rag.security import SecurityFilter, SecurityVerdict
from embeddings.embedding_pipeline import EmbeddingPipeline
from embeddings.vector_store import VectorStore, SearchResult
from prompts.prompt_templates import get_prompt_template


class RAGPipeline:
    """
    Orchestrates the complete RAG workflow.

    Pipeline:
    Documents -> DocumentProcessor -> Chunks -> Embeddings -> VectorStore
    Query -> SecurityFilter -> Retriever -> Context -> Generator -> Response

    Mirrors GCP architecture:
    Document AI -> Vertex AI Vector Search -> Vertex AI Text Generation
    """

    def __init__(
        self,
        chunk_strategy: str = "hybrid",
        chunk_size: int = 512,
        chunk_overlap: int = 128,
        embedding_model: str = "all-MiniLM-L6-v2",
        vector_store_path: str = "./chroma_db",
        collection_name: str = "rag_documents",
        use_reranking: bool = True,
        use_hybrid_search: bool = True,
        temperature: float = 0.3,
        max_context_tokens: int = 3000,
        security_enabled: bool = True,
        verbose: bool = True,
    ):
        self.verbose = verbose
        self.pipeline_initialized = False

        # Initialize components
        self.doc_processor = DocumentProcessor(
            chunk_strategy=chunk_strategy,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

        self.embedding_pipeline = EmbeddingPipeline(
            model_name=embedding_model,
            normalize=True,
        )

        self.vector_store = VectorStore(
            collection_name=collection_name,
            persist_directory=vector_store_path,
            embedding_dim=self.embedding_pipeline.embedding_dim,
        )

        self.retriever = Retriever(
            vector_store=self.vector_store,
            embedding_fn=self.embedding_pipeline.embed_text,
            use_reranking=use_reranking,
            use_hybrid_search=use_hybrid_search,
        )

        self.generator = Generator(
            use_local_llm=False,  # Set True if transformers+torch installed
            temperature=temperature,
        )

        self.security = SecurityFilter(
            enable_pii=security_enabled,
            enable_injection=security_enabled,
            enable_content_filter=security_enabled,
            enable_rate_limit=security_enabled,
        ) if security_enabled else None

        self.max_context_tokens = max_context_tokens
        self.documents: List[ProcessedDocument] = []

    def log(self, message: str) -> None:
        """Print log message if verbose mode is on."""
        if self.verbose:
            print(message)

    # ---- Document Processing ----

    def load_documents(
        self,
        source: str,
        recursive: bool = True,
        max_files: Optional[int] = None,
    ) -> int:
        """
        Load and process documents from a file or directory.

        Args:
            source: Path to file or directory
            recursive: Whether to scan subdirectories
            max_files: Maximum number of files to process

        Returns:
            Number of documents loaded
        """
        source_path = Path(source)

        if source_path.is_file():
            self.log(f"Processing single file: {source_path.name}")
            doc = self.doc_processor.process_file(str(source_path))
            self.documents = [doc]
            self.log(f"  -> {len(doc.chunks)} chunks")
            return 1

        elif source_path.is_dir():
            self.log(f"Processing directory: {source_path}")
            self.documents = self.doc_processor.process_directory(
                str(source_path),
                recursive=recursive,
                max_files=max_files,
            )
            total_chunks = sum(len(d.chunks) for d in self.documents)
            self.log(f"  -> {len(self.documents)} documents, {total_chunks} total chunks")
            return len(self.documents)

        else:
            raise FileNotFoundError(f"Source not found: {source}")

    # ---- Indexing ----

    def index_documents(self) -> int:
        """
        Generate embeddings for all document chunks and index them.

        Returns:
            Number of chunks indexed
        """
        if not self.documents:
            self.log("No documents to index. Load documents first.")
            return 0

        # Collect all chunks
        all_chunks: List[Chunk] = []
        for doc in self.documents:
            all_chunks.extend(doc.chunks)

        if not all_chunks:
            self.log("No chunks found in documents.")
            return 0

        self.log(f"Generating embeddings for {len(all_chunks)} chunks...")

        # Generate embeddings
        embedding_results = self.embedding_pipeline.embed_chunks(
            all_chunks,
            show_progress=self.verbose,
        )

        # Index in vector store
        self.log(f"Indexing embeddings in vector store...")
        num_indexed = self.vector_store.add_chunks_with_embeddings(embedding_results)

        self.log(f"  -> {num_indexed} chunks indexed successfully")
        self.pipeline_initialized = True

        return num_indexed

    # ---- Query Processing ----

    def query(
        self,
        question: str,
        user_id: str = "anonymous",
        template: str = "qa",
        top_k: int = 10,
        return_raw: bool = False,
    ) -> Dict[str, Any]:
        """
        Process a user query through the full RAG pipeline.

        Args:
            question: User's question
            user_id: User identifier for security checks
            template: Prompt template to use ('qa', 'summarize', 'compare', 'analytical', 'sql')
            top_k: Number of documents to retrieve
            return_raw: Include raw intermediate results

        Returns:
            Dict with answer, citations, confidence, and optionally raw results
        """
        # Step 1: Security check
        if self.security:
            blocked, security_results = self.security.is_query_blocked(question, user_id)
            if blocked:
                block_reason = self.security.get_block_reason(question, user_id)
                return {
                    "error": True,
                    "message": block_reason,
                    "security_results": [r.to_dict() for r in security_results],
                }

        # Step 2: Retrieve relevant documents
        retrieval_result = self.retriever.retrieve(
            question,
            return_all_metrics=return_raw,
        )

        retrieved_docs = retrieval_result["results"]

        if not retrieved_docs:
            return {
                "error": False,
                "query": question,
                "answer": "I could not find relevant information in the indexed documents to answer your question.",
                "citations": [],
                "confidence": 0.0,
                "num_docs_retrieved": 0,
            }

        # Step 3: Format context for prompt
        context_chunks, total_tokens = self.retriever.retrieve_and_format(
            question,
            max_tokens=self.max_context_tokens,
        )

        # Step 4: Build prompt using template
        prompt_fn = get_prompt_template(template)
        prompt = prompt_fn(question, context_chunks)

        # Step 5: Generate response
        response = self.generator.generate(
            prompt=prompt,
            query=question,
            chunks=context_chunks,
            template_name=template,
        )

        # Step 6: Security check on response
        if self.security:
            response_checks = self.security.check_response(response.answer)
            blocked_response = any(
                r.verdict == SecurityVerdict.BLOCK for r in response_checks
            )
            if blocked_response:
                return {
                    "error": False,
                    "query": question,
                    "answer": "The generated response was flagged by content filters. Please rephrase your question.",
                    "citations": [],
                    "confidence": 0.0,
                }

        # Step 7: Build result
        result = {
            "error": False,
            "query": question,
            "answer": response.answer,
            "citations": [c.to_dict() if hasattr(c, 'to_dict') else {
                "source_file": c.source_file,
                "text_snippet": c.text_snippet[:200],
            } for c in response.citations],
            "confidence": response.confidence_score,
            "num_docs_retrieved": len(retrieved_docs),
            "num_citations": len(response.citations),
            "template_used": template,
        }

        if return_raw:
            result["retrieval_details"] = {
                "num_results": retrieval_result["num_results"],
                "relevance_stats": retrieval_result.get("relevance_stats"),
                "expanded_queries": retrieval_result.get("expanded_queries", []),
            }
            result["generation_details"] = {
                "model": response.model_name,
                "total_tokens": response.total_tokens_used,
                "truncated": response.truncated,
            }

        return result

    def chat(self, user_id: str = "anonymous") -> None:
        """
        Interactive chat interface for the RAG pipeline.

        Type 'exit', 'quit', or 'q' to quit.
        Type '/help' for commands.
        """
        print("\n" + "=" * 60)
        print("  Enterprise RAG Pipeline - Interactive Query")
        print("=" * 60)
        print(f"  Documents indexed: {len(self.documents)}")
        print(f"  Vector store size: {self.vector_store.count()} chunks")
        print(f"  Security: {'ON' if self.security else 'OFF'}")
        print("=" * 60)
        print("  Commands:")
        print("    /help     - Show this help")
        print("    /stats    - Show pipeline statistics")
        print("    /template <name> - Switch template (qa, summarize, compare, analytical)")
        print("    exit/quit - Exit")
        print("=" * 60)

        current_template = "qa"

        while True:
            try:
                question = input("\n> Ask: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nExiting...")
                break

            if not question:
                continue

            if question.lower() in ("exit", "quit", "q"):
                print("Exiting...")
                break

            if question.startswith("/"):
                cmd = question[1:].split()
                if not cmd:
                    continue

                if cmd[0] == "help":
                    print("Commands: /help, /stats, /template <name>")
                elif cmd[0] == "stats":
                    stats = self.get_pipeline_stats()
                    for key, value in stats.items():
                        print(f"  {key}: {value}")
                elif cmd[0] == "template":
                    if len(cmd) > 1:
                        current_template = cmd[1]
                        print(f"  Switched to template: {current_template}")
                    else:
                        print(f"  Current template: {current_template}")
                else:
                    print(f"  Unknown command: {cmd[0]}")
                continue

            # Process query
            print("> Processing...")
            result = self.query(question, user_id=user_id, template=current_template)

            if result.get("error"):
                print(f"  Error: {result['message']}")
            else:
                print(f"\n> Answer: {result['answer']}")
                if result["citations"]:
                    print(f"\n  Citations:")
                    for i, citation in enumerate(result["citations"], 1):
                        print(f"    [{i}] {citation['source_file']}")
                print(f"\n  Confidence: {result['confidence']:.0%} | "
                      f"Docs: {result['num_docs_retrieved']} | "
                      f"Citations: {result['num_citations']}")

    # ---- Pipeline Management ----

    def get_pipeline_stats(self) -> Dict[str, Any]:
        """Get comprehensive pipeline statistics."""
        stats = {
            "documents_loaded": len(self.documents),
            "vector_store_size": self.vector_store.count(),
            "embedding_model": self.embedding_pipeline.model_name,
            "embedding_dimension": self.embedding_pipeline.embedding_dim,
            "collection_name": self.vector_store.collection_name,
            "chunk_strategy": self.doc_processor.chunk_strategy,
            "chunk_size": self.doc_processor.chunk_size,
            "chunk_overlap": self.doc_processor.chunk_overlap,
            "cache_size": self.embedding_pipeline._cache.size() if self.embedding_pipeline._cache else 0,
            "pipeline_initialized": self.pipeline_initialized,
        }

        if self.documents:
            total_chunks = sum(len(d.chunks) for d in self.documents)
            total_chars = sum(len(d.content) for d in self.documents)
            stats["total_chunks"] = total_chunks
            stats["total_characters"] = total_chars
            stats["file_types"] = list(set(d.file_type for d in self.documents))

        return stats

    def clear_index(self) -> None:
        """Clear the vector store index."""
        self.vector_store.delete_collection()
        self.documents = []
        self.pipeline_initialized = False
        self.log("Index cleared.")

    def save_pipeline(self, save_path: str = "./rag_pipeline_state") -> None:
        """Save pipeline state (document metadata, config)."""
        import json
        save_dir = Path(save_path)
        save_dir.mkdir(parents=True, exist_ok=True)

        state = {
            "documents": [d.to_dict() for d in self.documents],
            "config": {
                "chunk_strategy": self.doc_processor.chunk_strategy,
                "chunk_size": self.doc_processor.chunk_size,
                "chunk_overlap": self.doc_processor.chunk_overlap,
                "embedding_model": self.embedding_pipeline.model_name,
                "collection_name": self.vector_store.collection_name,
            }
        }

        with open(save_dir / "pipeline_state.json", "w") as f:
            json.dump(state, f, indent=2)

        self.log(f"Pipeline state saved to {save_path}")

    def load_pipeline(self, save_path: str = "./rag_pipeline_state") -> bool:
        """Load pipeline state from disk."""
        import json
        save_dir = Path(save_path)
        state_file = save_dir / "pipeline_state.json"

        if not state_file.exists():
            self.log(f"No saved state found at {save_path}")
            return False

        with open(state_file, "r") as f:
            state = json.load(f)

        # Restore document metadata (re-indexing still needed)
        self.log(f"Loaded state with {len(state['documents'])} documents")
        return True
