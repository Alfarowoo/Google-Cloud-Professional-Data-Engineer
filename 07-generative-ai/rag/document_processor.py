"""
Document Processor

Document processing pipeline with:
- PDF parsing (using PyMuPdf as local alternative to Document AI)
- Text extraction with structure preservation
- Document chunking with multiple strategies
- Metadata extraction (title, date, author, page numbers, section headers)

This module mirrors Google Cloud Document AI's document processing
but runs fully locally using open-source libraries.
"""

import os
import re
import hashlib
from datetime import datetime
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Union
from pathlib import Path

# Import chunkers
from .chunking_strategies import (
    BaseChunker,
    Chunk,
    get_chunker,
)


@dataclass
class ProcessedDocument:
    """Represents a fully processed document with chunks and metadata."""
    source_path: str
    filename: str
    file_type: str
    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    chunks: List[Chunk] = field(default_factory=list)
    doc_id: Optional[str] = None
    processed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "doc_id": self.doc_id,
            "source_path": self.source_path,
            "filename": self.filename,
            "file_type": self.file_type,
            "content_length": len(self.content),
            "metadata": self.metadata,
            "chunks": [c.to_dict() for c in self.chunks],
            "processed_at": self.processed_at,
        }


class DocumentProcessor:
    """
    Main document processing pipeline.

    Handles:
    - File type detection
    - Text extraction (PDF, TXT, MD, DOCX)
    - Structure preservation
    - Metadata extraction
    - Chunking via pluggable strategies

    Mirrors GCP Document AI's enterprise document processing workflow.
    """

    SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv", ".json", ".xml", ".html"}

    def __init__(
        self,
        chunk_strategy: str = "hybrid",
        chunk_size: int = 512,
        chunk_overlap: int = 128,
        **chunker_kwargs,
    ):
        self.chunk_strategy = chunk_strategy
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.chunker_kwargs = chunker_kwargs
        self._chunker: Optional[BaseChunker] = None

    @property
    def chunker(self) -> BaseChunker:
        """Lazy-loaded chunker instance."""
        if self._chunker is None:
            self._chunker = get_chunker(
                self.chunk_strategy,
                chunk_size=self.chunk_size,
                overlap=self.chunk_overlap,
                **self.chunker_kwargs,
            )
        return self._chunker

    def process_file(self, file_path: str) -> ProcessedDocument:
        """
        Process a single file through the entire pipeline:
        1. Detect file type
        2. Extract text with structure
        3. Extract metadata
        4. Chunk the text
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        ext = path.suffix.lower()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type: {ext}. "
                f"Supported: {self.SUPPORTED_EXTENSIONS}"
            )

        # Extract text based on file type
        content = self._extract_text(file_path, ext)

        # Extract document metadata
        metadata = self._extract_metadata(path, content)

        # Generate document ID
        doc_id = self._generate_doc_id(path, content)

        # Create processed document
        doc = ProcessedDocument(
            source_path=str(path.absolute()),
            filename=path.name,
            file_type=ext.lstrip("."),
            content=content,
            metadata=metadata,
            doc_id=doc_id,
            processed_at=datetime.now().isoformat(),
        )

        # Chunk the document
        doc.chunks = self.chunker.chunk(content, metadata)

        return doc

    def process_directory(
        self,
        directory_path: str,
        recursive: bool = True,
        max_files: Optional[int] = None,
    ) -> List[ProcessedDocument]:
        """
        Process all supported files in a directory.

        Args:
            directory_path: Path to directory containing documents
            recursive: Whether to scan subdirectories
            max_files: Maximum number of files to process

        Returns:
            List of ProcessedDocument objects
        """
        path = Path(directory_path)
        if not path.is_dir():
            raise NotADirectoryError(f"Not a directory: {directory_path}")

        # Collect files
        if recursive:
            files = list(path.rglob("*"))
        else:
            files = list(path.glob("*"))

        # Filter supported files
        supported = [
            f for f in files
            if f.is_file() and f.suffix.lower() in self.SUPPORTED_EXTENSIONS
        ]

        if max_files:
            supported = supported[:max_files]

        if not supported:
            print(f"  No supported files found in {directory_path}")
            return []

        # Process each file
        documents = []
        for i, file_path in enumerate(supported):
            print(f"  Processing [{i + 1}/{len(supported)}]: {file_path.name}")
            try:
                doc = self.process_file(str(file_path))
                documents.append(doc)
                print(f"    -> {len(doc.chunks)} chunks created")
            except Exception as e:
                print(f"    -> ERROR: {e}")

        return documents

    def _extract_text(self, file_path: str, ext: str) -> str:
        """Extract text from a file based on its extension."""
        if ext == ".pdf":
            return self._extract_pdf_text(file_path)
        elif ext in (".txt", ".md", ".csv"):
            return self._extract_plain_text(file_path)
        elif ext == ".json":
            return self._extract_json_text(file_path)
        elif ext == ".xml":
            return self._extract_xml_text(file_path)
        elif ext == ".html":
            return self._extract_html_text(file_path)
        else:
            return self._extract_plain_text(file_path)

    def _extract_pdf_text(self, file_path: str) -> str:
        """
        Extract text from PDF using PyMuPdf (fitz).

        Mirrors Document AI's OCR and layout parsing but runs locally.
        Preserves structure with page breaks and paragraph spacing.
        """
        try:
            import fitz  # PyMuPDF
        except ImportError:
            # Fallback to pdfplumber
            try:
                import pdfplumber
                return self._extract_pdf_plumber(file_path)
            except ImportError:
                # Fallback to PyPDF2
                try:
                    import PyPDF2
                    return self._extract_pdf_pypdf2(file_path)
                except ImportError:
                    raise ImportError(
                        "No PDF library found. Install one: "
                        "pip install pymupdf pdfplumber PyPDF2"
                    )

        texts = []
        try:
            doc = fitz.open(file_path)
            for page_num, page in enumerate(doc):
                # Get text with structure preservation
                page_text = page.get_text("text")
                # Add page marker for structure preservation
                texts.append(f"\n[PAGE {page_num + 1}]\n{page_text}")

            doc.close()
        except Exception as e:
            raise RuntimeError(f"PyMuPDF extraction failed: {e}")

        return "\n".join(texts)

    def _extract_pdf_plumber(self, file_path: str) -> str:
        """Extract PDF text using pdfplumber."""
        import pdfplumber
        texts = []
        with pdfplumber.open(file_path) as pdf:
            for page_num, page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                texts.append(f"\n[PAGE {page_num + 1}]\n{page_text}")
        return "\n".join(texts)

    def _extract_pdf_pypdf2(self, file_path: str) -> str:
        """Extract PDF text using PyPDF2."""
        import PyPDF2
        texts = []
        with open(file_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page_num, page in enumerate(reader.pages):
                page_text = page.extract_text() or ""
                texts.append(f"\n[PAGE {page_num + 1}]\n{page_text}")
        return "\n".join(texts)

    def _extract_plain_text(self, file_path: str) -> str:
        """Extract text from plain text files."""
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    def _extract_json_text(self, file_path: str) -> str:
        """Extract text from JSON files."""
        import json
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return json.dumps(data, indent=2)

    def _extract_xml_text(self, file_path: str) -> str:
        """Extract text from XML files."""
        try:
            import xml.etree.ElementTree as ET
            tree = ET.parse(file_path)
            root = tree.getroot()
            return ET.tostring(root, encoding="unicode")
        except Exception:
            return self._extract_plain_text(file_path)

    def _extract_html_text(self, file_path: str) -> str:
        """Extract text from HTML files."""
        try:
            from bs4 import BeautifulSoup
            with open(file_path, "r", encoding="utf-8") as f:
                soup = BeautifulSoup(f.read(), "html.parser")
            # Remove script and style elements
            for script in soup(["script", "style"]):
                script.decompose()
            text = soup.get_text(separator="\n")
            # Clean up extra whitespace
            lines = (line.strip() for line in text.splitlines())
            return "\n".join(line for line in lines if line)
        except ImportError:
            # Basic HTML tag stripping
            text = self._extract_plain_text(file_path)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text)
            return text.strip()

    def _extract_metadata(self, path: Path, content: str) -> Dict[str, Any]:
        """
        Extract metadata from document content.

        Extracts:
        - Title (from first heading or filename)
        - Date (if found in content)
        - Author (if found in content)
        - Page count (from page markers)
        - Section headers (markdown headings)
        - Word and character counts
        """
        metadata = {
            "filename": path.name,
            "file_size_bytes": path.stat().st_size,
            "char_count": len(content),
            "word_count": len(content.split()),
            "line_count": len(content.splitlines()),
        }

        # Extract title from first heading or first line
        title = self._extract_title(content, path.stem)
        if title:
            metadata["title"] = title

        # Extract date
        date = self._extract_date(content)
        if date:
            metadata["date"] = date

        # Extract author
        author = self._extract_author(content)
        if author:
            metadata["author"] = author

        # Extract section headers
        sections = self._extract_sections(content)
        if sections:
            metadata["sections"] = sections

        # Count pages if PDF markers exist
        page_markers = re.findall(r'\[PAGE (\d+)\]', content)
        if page_markers:
            metadata["page_count"] = len(page_markers)

        return metadata

    def _extract_title(self, content: str, fallback: str) -> Optional[str]:
        """Extract document title from content."""
        # Try first markdown heading
        h1_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
        if h1_match:
            return h1_match.group(1).strip()

        # Try first line (if short)
        first_line = content.split("\n")[0].strip()
        if first_line and len(first_line) < 200:
            return first_line

        return fallback

    def _extract_date(self, content: str) -> Optional[str]:
        """Extract date from document content."""
        # Common date patterns
        date_patterns = [
            r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b',
            r'\b\d{1,2}/\d{1,2}/\d{4}\b',
            r'\b\d{4}-\d{2}-\d{2}\b',
            r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2},?\s+\d{4}\b',
        ]
        for pattern in date_patterns:
            match = re.search(pattern, content)
            if match:
                return match.group(0)
        return None

    def _extract_author(self, content: str) -> Optional[str]:
        """Extract author from document content."""
        patterns = [
            r'(?:Author|By|Written by)[:\s]+(.+)$',
            r'(?:Prepared by|Prepared for)[:\s]+(.+)$',
        ]
        for pattern in patterns:
            match = re.search(pattern, content, re.MULTILINE | re.IGNORECASE)
            if match:
                return match.group(1).strip()
        return None

    def _extract_sections(self, content: str) -> List[str]:
        """Extract section headers from markdown content."""
        headings = re.findall(r'^#{1,6}\s+(.+)$', content, re.MULTILINE)
        return [h.strip() for h in headings]

    def _generate_doc_id(self, path: Path, content: str) -> str:
        """Generate a unique document ID."""
        raw = f"{path.absolute()}:{content[:100]}:{path.stat().st_size}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]
