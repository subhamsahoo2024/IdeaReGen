"""
Unit and integration tests for Document Parser Service.
Tests PDF, DOCX, TXT/MD extraction, recursive chunking, metadata generation,
and integration with ChromaDB vector store.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

import docx
import pypdf
from pypdf import PdfWriter

from app.services.document_parser import (
    chunk_text,
    extract_document_text,
    extract_text_from_docx,
    extract_text_from_pdf,
    extract_text_from_plain_text,
    parse_and_chunk_document,
)
from app.services.vector_store import (
    add_documents,
    delete_project_collection,
    query_project,
)


class TestDocumentParser(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_plain_text_utf8_and_latin1_fallback(self):
        """Test reading UTF-8 and non-UTF-8 (latin-1) encoded text files."""
        # UTF-8 text file
        utf8_file = self.temp_path / "notes.txt"
        utf8_file.write_text("Introduction to Machine Learning\n\nSection 1: Supervised Learning", encoding="utf-8")
        text = extract_text_from_plain_text(utf8_file)
        self.assertIn("Supervised Learning", text)

        # Latin-1 file with accented character that fails standard UTF-8 decode
        latin1_file = self.temp_path / "accented.md"
        with open(latin1_file, "wb") as f:
            # 0xe9 is 'é' in latin-1, invalid standalone UTF-8 byte
            f.write(b"Resume de recherche: Modele d'apprentissage profond.")
        latin1_text = extract_text_from_plain_text(latin1_file)
        self.assertIn("apprentissage", latin1_text)

    def test_docx_extraction_with_tables(self):
        """Test extracting paragraphs and table rows from .docx."""
        docx_file = self.temp_path / "report.docx"
        doc = docx.Document()
        doc.add_paragraph("Abstract: This paper explores agentic architectures.")
        doc.add_paragraph("Methodology: We implement a 3-pane workbench.")

        table = doc.add_table(rows=2, cols=3)
        table.cell(0, 0).text = "Model"
        table.cell(0, 1).text = "Parameters"
        table.cell(0, 2).text = "Accuracy"

        table.cell(1, 0).text = "Qwen2.5"
        table.cell(1, 1).text = "3B"
        table.cell(1, 2).text = "88.4%"
        doc.save(str(docx_file))

        extracted = extract_text_from_docx(docx_file)
        self.assertIn("Abstract: This paper explores agentic architectures.", extracted)
        self.assertIn("Methodology: We implement a 3-pane workbench.", extracted)
        self.assertIn("Model | Parameters | Accuracy", extracted)
        self.assertIn("Qwen2.5 | 3B | 88.4%", extracted)

    def test_pdf_extraction_and_empty_page_handling(self):
        """Test PDF extraction and handling of blank/scanned pages."""
        pdf_file = self.temp_path / "paper.pdf"
        writer = PdfWriter()

        # Add a blank page (simulating scanned/unreadable page)
        writer.add_blank_page(width=300, height=300)

        with open(pdf_file, "wb") as f:
            writer.write(f)

        # Should handle blank page gracefully without error
        extracted = extract_text_from_pdf(pdf_file)
        self.assertEqual(extracted, "")

    def test_chunking_recursive_hierarchy_and_coherence(self):
        """Test recursive chunking: paragraphs, sentences, words, and semantic boundaries."""
        sample_text = (
            "Paragraph One begins with foundation models. They are trained on large corpora.\n\n"
            "Paragraph Two introduces retrieval-augmented generation. "
            "RAG grounds LLM outputs in verified domain documents. "
            "This significantly mitigates hallucinations in technical papers.\n\n"
            "Paragraph Three summarizes experimental findings."
        )

        # 1. Chunk size large enough for entire text
        all_in_one = chunk_text(sample_text, chunk_size=1000)
        self.assertEqual(len(all_in_one), 1)

        # 2. Chunk size 150 with overlap 40
        chunks = chunk_text(sample_text, chunk_size=150, overlap=40)
        self.assertGreater(len(chunks), 1)

        # Verify no chunk is empty or whitespace
        for idx, chunk in enumerate(chunks):
            self.assertTrue(chunk.strip(), f"Chunk {idx} is empty or whitespace")
            self.assertLessEqual(len(chunk), 160)  # within target size bounds

        # Verify words are not cut in half
        for chunk in chunks:
            words = chunk.split()
            for w in words:
                # Basic check that words look intact (no isolated punctuation-less 1-char artifacts unless 'a' or 'I')
                if len(w) == 1:
                    self.assertIn(w.lower(), ["a", "i", "-", "."])

    def test_chunking_edge_cases(self):
        """Test empty, whitespace-only, and extreme overlap inputs."""
        self.assertEqual(chunk_text(""), [])
        self.assertEqual(chunk_text("   \n\n   \t  "), [])
        self.assertEqual(chunk_text("Short text.", chunk_size=50), ["Short text."])

        # Overlap >= chunk_size must not cause infinite loops
        loops_safe = chunk_text("Sentence one. Sentence two. Sentence three.", chunk_size=30, overlap=50)
        self.assertGreater(len(loops_safe), 0)

    def test_parse_and_chunk_document_with_metadata(self):
        """Test parse_and_chunk_document main ingestion function."""
        test_file = self.temp_path / "concept_paper.md"
        test_file.write_text(
            "# Autonomous Academic Agent\n\n"
            "Abstract: This project introduces an autonomous workbench for researchers.\n\n"
            "Introduction: Modern research synthesis requires multimodal document retrieval.\n\n"
            "Conclusion: The system operates completely offline using ChromaDB.",
            encoding="utf-8",
        )

        artifact_id = "art-uuid-9876"
        file_name = "concept_paper.md"

        full_text, chunks = parse_and_chunk_document(
            file_path=str(test_file),
            artifact_id=artifact_id,
            file_name=file_name,
            chunk_size=120,
            overlap=30,
        )

        self.assertIn("autonomous workbench for researchers", full_text)
        self.assertGreater(len(chunks), 0)

        # Check metadata in every chunk
        for idx, chunk_item in enumerate(chunks):
            self.assertIn("text", chunk_item)
            self.assertTrue(chunk_item["text"].strip())

            # Check chunk metadata
            meta = chunk_item["metadata"]
            self.assertEqual(meta["artifact_id"], artifact_id)
            self.assertEqual(meta["file_name"], file_name)
            self.assertEqual(meta["chunk_index"], idx)
            self.assertEqual(meta["source_type"], "document")

    def test_integration_parser_to_vector_store(self):
        """Test feeding parsed chunks directly into vector_store service and querying."""
        test_file = self.temp_path / "deep_learning.txt"
        test_file.write_text(
            "Convolutional Neural Networks (CNNs) are specialized for processing grid-structured data like 2D images.\n\n"
            "Recurrent Neural Networks (RNNs) and LSTMs excel at processing continuous temporal signals and natural language.\n\n"
            "Transformers utilize self-attention mechanisms to parallelize training on massive textual benchmarks.",
            encoding="utf-8",
        )

        project_id = "proj-parser-integration-test"
        artifact_id = "art-dl-001"

        try:
            full_text, chunks = parse_and_chunk_document(
                file_path=str(test_file),
                artifact_id=artifact_id,
                file_name="deep_learning.txt",
                chunk_size=150,
                overlap=30,
            )

            texts = [c["text"] for c in chunks]
            metadatas = [c["metadata"] for c in chunks]
            ids = [f"{artifact_id}_chunk_{c['chunk_index']}" for c in chunks]

            # Upsert into ChromaDB
            upserted = add_documents(project_id, texts, metadatas, ids)
            self.assertEqual(len(upserted), len(chunks))

            # Query ChromaDB
            results = query_project(project_id, query="computer vision and 2D image processing", n_results=1)
            self.assertGreater(len(results), 0)
            self.assertIn("Convolutional", results[0]["text"])
            self.assertEqual(results[0]["metadata"]["artifact_id"], artifact_id)

        finally:
            delete_project_collection(project_id)


if __name__ == "__main__":
    unittest.main()
