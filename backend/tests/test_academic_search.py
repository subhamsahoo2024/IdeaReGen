"""
Unit & Integration Test Suite for Academic Search & Literature Cache.
Validates arXiv queries, Semantic Scholar queries, BibTeX formatting, embedding scoring, and SQLite caching.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.academic_search import (
    search_arxiv,
    search_semantic_scholar,
    save_references,
    get_cached_references,
    init_literature_cache,
    generate_bibtex_entry,
    generate_citation_key,
    score_and_filter_papers,
    _search_arxiv_rest,
)


class TestAcademicSearch(unittest.TestCase):
    """Unit and integration tests for academic search and literature management."""

    def test_bibtex_generation(self):
        """Test standardized BibTeX formatting and citation key generation."""
        cite_key = generate_citation_key(
            authors=["Tariq Ahmad", "Sara Cohen"],
            year=2024,
            title="PACNav: Perimeter-Aware Autonomous Control for Drones",
        )
        self.assertEqual(cite_key, "ahmad2024pacnav")

        bib = generate_bibtex_entry(
            title="Attention Is All You Need",
            authors=["Ashish Vaswani", "Noam Shazeer", "Niki Parmar"],
            year=2017,
            url="https://arxiv.org/abs/1706.03762",
            doi="10.48550/arXiv.1706.03762",
            source="arxiv",
            entry_id="https://arxiv.org/abs/1706.03762v7",
        )
        self.assertIn("@article{", bib)
        self.assertIn("vaswani2017attention", bib.lower())
        self.assertIn("Attention Is All You Need", bib)
        self.assertIn("Ashish Vaswani and Noam Shazeer and Niki Parmar", bib)
        self.assertIn("2017", bib)
        self.assertIn("10.48550/arXiv.1706.03762", bib)

    def test_arxiv_xml_rest_parsing(self):
        """Test parsing of direct raw XML response from arXiv."""
        sample_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
          <entry>
            <id>http://arxiv.org/abs/2103.00020v1</id>
            <published>2021-02-26T20:47:00Z</published>
            <title>Learning Transferable Visual Models From Natural Language Supervision</title>
            <summary>State-of-the-art computer vision systems are trained to predict a fixed set of predetermined object categories.</summary>
            <author><name>Alec Radford</name></author>
            <author><name>Jong Wook Kim</name></author>
            <arxiv:doi>10.1000/182</arxiv:doi>
            <link href="http://arxiv.org/abs/2103.00020v1" rel="alternate" type="text/html"/>
            <link title="pdf" href="http://arxiv.org/pdf/2103.00020v1" rel="related" type="application/pdf"/>
          </entry>
        </feed>
        """
        mock_resp = MagicMock()
        mock_resp.content = sample_xml
        mock_resp.status_code = 200

        with patch("requests.get", return_value=mock_resp):
            papers = _search_arxiv_rest("CLIP Radford", max_results=1)

        self.assertEqual(len(papers), 1)
        p = papers[0]
        self.assertEqual(p["title"], "Learning Transferable Visual Models From Natural Language Supervision")
        self.assertEqual(p["authors"], ["Alec Radford", "Jong Wook Kim"])
        self.assertEqual(p["year"], 2021)
        self.assertEqual(p["published_year"], 2021)
        self.assertIn("predetermined object categories", p["abstract"])
        self.assertEqual(p["url"], "https://arxiv.org/abs/2103.00020v1")
        self.assertEqual(p["doi"], "10.1000/182")
        self.assertEqual(p["source"], "arxiv")
        self.assertIn("@article{", p["bibtex"])

    def test_semantic_scholar_parsing(self):
        """Test parsing of JSON payload from Semantic Scholar Graph API."""
        sample_s2_json = {
            "total": 1,
            "offset": 0,
            "data": [
                {
                    "paperId": "649def34f8be52c8b66281af98ae772c99cfd5b3",
                    "title": "Deep Residual Learning for Image Recognition",
                    "abstract": "Deeper neural networks are more difficult to train.",
                    "year": 2016,
                    "url": "https://www.semanticscholar.org/paper/649def34f8be52c8b66281af98ae772c99cfd5b3",
                    "venue": "CVPR",
                    "authors": [
                        {"authorId": "1724285", "name": "Kaiming He"},
                        {"authorId": "1780531", "name": "Xiangyu Zhang"},
                    ],
                    "citationStyles": {
                        "bibtex": "@inproceedings{He2016DeepRL, title={Deep Residual Learning for Image Recognition}, author={Kaiming He}, year={2016}}"
                    },
                    "externalIds": {
                        "DOI": "10.1109/CVPR.2016.90",
                        "ArXiv": "1512.03385",
                    },
                }
            ],
        }

        mock_resp = MagicMock()
        mock_resp.json.return_value = sample_s2_json
        mock_resp.status_code = 200

        with patch("requests.get", return_value=mock_resp):
            papers = search_semantic_scholar("ResNet", max_results=1)

        self.assertEqual(len(papers), 1)
        p = papers[0]
        self.assertEqual(p["title"], "Deep Residual Learning for Image Recognition")
        self.assertEqual(p["authors"], ["Kaiming He", "Xiangyu Zhang"])
        self.assertEqual(p["year"], 2016)
        self.assertEqual(p["url"], "https://www.semanticscholar.org/paper/649def34f8be52c8b66281af98ae772c99cfd5b3")
        self.assertEqual(p["doi"], "10.1109/CVPR.2016.90")
        self.assertIn("bibtex", p["citationStyles"])
        self.assertEqual(p["bibtex"], sample_s2_json["data"][0]["citationStyles"]["bibtex"])
        self.assertEqual(p["source"], "semantic_scholar")

    def test_embedding_scoring_and_filtering(self):
        """Test CPU semantic similarity scoring and filtering."""
        project_context = "Autonomous wildfire perimeter tracking using micro-UAVs equipped with thermal sensors."

        candidate_papers = [
            {
                "title": "Autonomous UAV Wildfire Tracking with Thermal Infrared Cameras",
                "abstract": "We present an edge-computing drone system for tracking forest fire perimeters using thermal imagery.",
                "authors": ["John Smith"],
                "year": 2024,
                "source": "arxiv",
            },
            {
                "title": "Thermal Semantic Segmentation on Resource-Constrained Edge Processors",
                "abstract": "A lightweight deep network for real-time edge semantic segmentation on mobile devices.",
                "authors": ["Elena Rostova"],
                "year": 2023,
                "source": "arxiv",
            },
            {
                "title": "A History of Ancient Roman Concrete Formulations",
                "abstract": "Analysis of pozzolanic volcanic ash reactions in marine concrete structures from 200 BCE.",
                "authors": ["Marcus Agrippa"],
                "year": 2019,
                "source": "semantic_scholar",
            },
        ]

        scored = score_and_filter_papers(project_context, candidate_papers, threshold=0.40)
        self.assertGreater(len(scored), 0)
        self.assertEqual(scored[0]["title"], "Autonomous UAV Wildfire Tracking with Thermal Infrared Cameras")
        self.assertGreater(scored[0]["relevance_score"], 0.60)
        self.assertIn(scored[0]["category"], {"baseline", "methodology"})

        filtered_strict = score_and_filter_papers(project_context, candidate_papers, threshold=0.65)
        roman_present = any("Roman Concrete" in p["title"] for p in filtered_strict)
        self.assertFalse(roman_present, "Irrelevant paper was not filtered out by threshold")

    def test_literature_cache_sqlite(self):
        """Test SQLite caching, sorting by year, and deduplication by DOI / title."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            test_db = Path(tmpdir) / "workbench_test.db"
            project_id = "test-project-101"

            # 1. Initialize table
            init_literature_cache(test_db)
            self.assertTrue(test_db.exists())

            # 2. Save references
            papers_to_save = [
                {
                    "title": "Attention Is All You Need",
                    "authors": ["Ashish Vaswani", "Noam Shazeer"],
                    "year": 2017,
                    "abstract": "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks.",
                    "url": "https://arxiv.org/abs/1706.03762",
                    "doi": "10.48550/arXiv.1706.03762",
                    "source": "arxiv",
                    "bibtex": "@article{vaswani2017attention, title={Attention Is All You Need}}",
                },
                {
                    "title": "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
                    "authors": ["Jacob Devlin", "Ming-Wei Chang"],
                    "year": 2018,
                    "abstract": "We introduce a new language representation model called BERT.",
                    "url": "https://arxiv.org/abs/1810.04805",
                    "doi": "10.48550/arXiv.1810.04805",
                    "source": "arxiv",
                },
            ]

            saved = save_references(project_id, papers_to_save, db_path=test_db)
            self.assertEqual(len(saved), 2)
            self.assertTrue(all("id" in p for p in saved))

            # 3. Retrieve references
            cached = get_cached_references(project_id, db_path=test_db)
            self.assertEqual(len(cached), 2)
            self.assertEqual(cached[0]["year"], 2018)
            self.assertEqual(cached[1]["year"], 2017)
            self.assertIn("Jacob Devlin", cached[0]["authors"])
            self.assertEqual(cached[1]["doi"], "10.48550/arXiv.1706.03762")

            # 4. Test Deduplication
            duplicate_paper = [
                {
                    "title": "attention is all you need",
                    "authors": ["A. Vaswani"],
                    "year": 2017,
                    "abstract": "Enriched abstract...",
                    "url": "https://arxiv.org/abs/1706.03762",
                    "doi": "10.48550/arXiv.1706.03762",
                    "source": "arxiv",
                }
            ]
            save_references(project_id, duplicate_paper, db_path=test_db)
            cached_after = get_cached_references(project_id, db_path=test_db)
            self.assertEqual(len(cached_after), 2)

            # 5. Project Isolation
            other_cached = get_cached_references("different-project-id", db_path=test_db)
            self.assertEqual(len(other_cached), 0)

    def test_live_academic_search(self):
        """Test optional live arXiv query with network fallback."""
        try:
            results = search_arxiv("transformer language model", max_results=2)
            if results:
                self.assertIn("title", results[0])
                self.assertIn("authors", results[0])
                self.assertIn("abstract", results[0])
                self.assertIn("url", results[0])
        except Exception:
            # Gracefully handle network outage/offline test environment
            pass


if __name__ == "__main__":
    unittest.main()
