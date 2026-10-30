"""
Unit and integration tests for Multimodal Vision Parser Service.
Tests structured prompt generation, JSON parsing, 1-3 rich ChromaDB chunk creation,
fallback provider abstractions, and integration with ChromaDB vector store.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from PIL import Image

from app.services.vision_parser import (
    STRUCTURED_VISION_PROMPT,
    GeminiVisionProvider,
    OllamaVisionProvider,
    VisionProvider,
    VisionProviderError,
    VisionServiceError,
    _clean_and_parse_json,
    _generate_vision_chunks,
    analyze_project_diagram,
    get_image_mime_type,
)
from app.services.vector_store import (
    add_documents,
    delete_project_collection,
    query_project,
)


class MockVisionProvider(VisionProvider):
    """Deterministic mock provider simulating Gemini / Moondream2 output."""

    def __init__(self, mock_response: dict):
        self.mock_response = mock_response

    def analyze(self, image_path: Path, prompt: str) -> dict:
        return self.mock_response


class TestVisionParser(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)

        # Create a valid test image using PIL
        self.test_img_path = self.temp_path / "architecture_diagram.png"
        img = Image.new("RGB", (200, 200), color=(73, 109, 137))
        img.save(self.test_img_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_image_mime_detection(self):
        """Test MIME type mapping for supported extensions."""
        self.assertEqual(get_image_mime_type(Path("test.png")), "image/png")
        self.assertEqual(get_image_mime_type(Path("test.jpg")), "image/jpeg")
        self.assertEqual(get_image_mime_type(Path("test.jpeg")), "image/jpeg")
        self.assertEqual(get_image_mime_type(Path("test.webp")), "image/webp")
        self.assertEqual(get_image_mime_type(Path("test.bmp")), "image/bmp")

    def test_structured_prompt_contents(self):
        """Verify prompt contains all required academic reviewer and architecture criteria."""
        self.assertIn("architecture diagram", STRUCTURED_VISION_PROMPT)
        self.assertIn("Diagram Type", STRUCTURED_VISION_PROMPT)
        self.assertIn("Core Components & Entities", STRUCTURED_VISION_PROMPT)
        self.assertIn("Direction of Data Flow", STRUCTURED_VISION_PROMPT)
        self.assertIn("Underlying Methodology", STRUCTURED_VISION_PROMPT)
        self.assertIn("Summary description (2-3 paragraphs)", STRUCTURED_VISION_PROMPT)

    def test_json_extraction_and_cleaning(self):
        """Test JSON parsing with raw text, markdown fences, and heuristic recovery."""
        # Clean JSON
        raw_clean = '{"diagram_type": "Data Flow", "key_entities": ["API", "DB"], "summary": "Flow description."}'
        parsed = _clean_and_parse_json(raw_clean)
        self.assertEqual(parsed["diagram_type"], "Data Flow")
        self.assertEqual(len(parsed["key_entities"]), 2)

        # Markdown fenced JSON
        raw_fenced = '```json\n{"diagram_type": "Sequence Diagram", "key_entities": ["Client", "Server"], "summary": "Sequence."}\n```'
        parsed_fenced = _clean_and_parse_json(raw_fenced)
        self.assertEqual(parsed_fenced["diagram_type"], "Sequence Diagram")

        # Malformed fallback
        raw_malformed = "This is not JSON at all, but plain descriptive text."
        parsed_malformed = _clean_and_parse_json(raw_malformed)
        self.assertIn("summary", parsed_malformed)
        self.assertEqual(parsed_malformed["summary"], raw_malformed)

    def test_chunk_generation_structure(self):
        """Test formatting 1-3 rich descriptive text blocks for ChromaDB indexing."""
        diagram_type = "Block Architecture"
        key_entities = ["FastAPI Gateway", "ChromaDB Storage", "Ollama LLM Engine"]
        data_flow = "Client sends query -> Gateway routes request -> ChromaDB computes nearest neighbors."
        methodology = "Sequential model loading with CPU inference pipeline."
        summary = (
            "Paragraph 1: The system represents a local privacy-first copilot workbench designed for academic research. "
            "It isolates user projects into dedicated workspaces and computes dense vector embeddings.\n\n"
            "Paragraph 2: Multimodal parsing digests both text and visual artifacts, routing architecture diagrams through "
            "Gemini or Moondream2 to extract core entities, protocols, and architectural workflows."
        )

        chunks = _generate_vision_chunks(
            diagram_type=diagram_type,
            key_entities=key_entities,
            data_flow=data_flow,
            methodology=methodology,
            summary=summary,
        )

        # Should generate 1-3 chunks
        self.assertTrue(1 <= len(chunks) <= 3)

        for idx, chunk in enumerate(chunks):
            self.assertIn("text", chunk)
            self.assertIn("metadata", chunk)
            self.assertEqual(chunk["source_type"], "diagram_analysis")
            self.assertEqual(chunk["metadata"]["diagram_type"], diagram_type)
            self.assertEqual(chunk["chunk_index"], idx)

        # Chunk 1 must contain entities
        self.assertIn("FastAPI Gateway", chunks[0]["text"])
        self.assertIn("ChromaDB Storage", chunks[0]["text"])

    def test_analyze_project_diagram_with_mock_provider(self):
        """Test analyze_project_diagram returns exact required dictionary schema."""
        mock_data = {
            "diagram_type": "Microservices Architecture",
            "key_entities": ["Auth Service", "Embedding Pipeline", "Vector DB"],
            "data_flow_and_relationships": "Auth verifies tokens before pipeline embeds documents.",
            "methodology_or_workflow": "Asynchronous event-driven workflow.",
            "summary": "Detailed summary describing the entire decoupled microservices architecture for researchers.",
        }
        mock_provider = MockVisionProvider(mock_data)

        result = analyze_project_diagram(
            image_path=str(self.test_img_path),
            context_hint="Research project for medical imaging copilot",
            provider=mock_provider,
        )

        # Check required return format
        self.assertIn("summary", result)
        self.assertIn("diagram_type", result)
        self.assertIn("key_entities", result)
        self.assertIn("chunks", result)

        self.assertIsInstance(result["summary"], str)
        self.assertIsInstance(result["diagram_type"], str)
        self.assertIsInstance(result["key_entities"], list)
        self.assertIsInstance(result["chunks"], list)

        self.assertEqual(result["diagram_type"], "Microservices Architecture")
        self.assertEqual(len(result["key_entities"]), 3)
        self.assertTrue(1 <= len(result["chunks"]) <= 3)

    def test_vision_provider_selection_respects_backend(self):
        """Verifies analyze_project_diagram defaults to OllamaVisionProvider when LLM_BACKEND=local."""
        with patch.dict(os.environ, {"LLM_BACKEND": "local"}):
            with patch.object(OllamaVisionProvider, "analyze") as mock_ollama_analyze:
                mock_ollama_analyze.return_value = {
                    "diagram_type": "Local Diagram",
                    "key_entities": ["Local Module"],
                    "data_flow_and_relationships": "Local flow",
                    "methodology_or_workflow": "Local workflow",
                    "summary": "Local summary",
                }
                res = analyze_project_diagram(image_path=str(self.test_img_path))
                mock_ollama_analyze.assert_called_once()
                self.assertEqual(res["diagram_type"], "Local Diagram")

    def test_invalid_image_handling(self):
        """Test invalid file path and corrupted image file handling."""
        # Non-existent file
        with self.assertRaises(FileNotFoundError):
            analyze_project_diagram("non_existent_file.png")

        # Unsupported extension
        text_file = self.temp_path / "notes.txt"
        text_file.write_text("Not an image.")
        with self.assertRaises(ValueError):
            analyze_project_diagram(str(text_file))

        # Corrupted image file
        corrupt_img = self.temp_path / "corrupt.png"
        corrupt_img.write_bytes(b"Not a valid png header")
        with self.assertRaises(ValueError):
            analyze_project_diagram(str(corrupt_img))

    def test_integration_vision_chunks_to_vector_store(self):
        """Test indexing vision chunks directly into ChromaDB and running semantic queries."""
        mock_data = {
            "diagram_type": "Convolutional Neural Network Architecture",
            "key_entities": ["Input Layer", "Conv2D Feature Extractor", "Max Pooling", "Dense Classifier"],
            "data_flow_and_relationships": "Raw 256x256 image flows through 3 Conv2D layers before dense softmax output.",
            "methodology_or_workflow": "Supervised image classification pipeline with backpropagation.",
            "summary": (
                "The schematic depicts a deep convolutional vision architecture for classifying biomedical scans. "
                "The feature extraction backbone computes hierarchical spatial representations followed by max pooling."
            ),
        }
        mock_provider = MockVisionProvider(mock_data)

        result = analyze_project_diagram(
            image_path=str(self.test_img_path),
            context_hint="Biomedical image classification paper",
            provider=mock_provider,
        )

        project_id = "proj-vision-integration-test"
        artifact_id = "art-vision-001"

        try:
            texts = [c["text"] for c in result["chunks"]]
            metadatas = [
                {**c["metadata"], "artifact_id": artifact_id}
                for c in result["chunks"]
            ]
            ids = [f"{artifact_id}_chunk_{c['chunk_index']}" for c in result["chunks"]]

            # Upsert into ChromaDB
            upserted = add_documents(project_id, texts, metadatas, ids)
            self.assertEqual(len(upserted), len(result["chunks"]))

            # Query ChromaDB with semantic query
            matches = query_project(project_id, query="Conv2D feature extractor and spatial pooling", n_results=1)
            self.assertGreater(len(matches), 0)
            self.assertEqual(matches[0]["metadata"]["artifact_id"], artifact_id)
            self.assertIn("Conv2D", matches[0]["text"])

        finally:
            delete_project_collection(project_id)


if __name__ == "__main__":
    unittest.main()
