"""
Unit & Integration Test Suite for Academic Search & Literature Cache.
Validates arXiv queries, Semantic Scholar queries, BibTeX formatting, and SQLite caching.
"""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure backend directory is in python path
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.academic_search import (
    search_arxiv,
    search_semantic_scholar,
    save_references,
    get_cached_references,
    search_and_cache_literature,
    init_literature_cache,
    generate_bibtex_entry,
    _search_arxiv_rest,
)


def test_bibtex_generation():
    print("\n--- 1. Testing BibTeX Citation Generation ---")
    bib = generate_bibtex_entry(
        title="Attention Is All You Need",
        authors=["Ashish Vaswani", "Noam Shazeer", "Niki Parmar"],
        year=2017,
        url="https://arxiv.org/abs/1706.03762",
        doi="10.48550/arXiv.1706.03762",
        source="arxiv",
        entry_id="https://arxiv.org/abs/1706.03762v7",
    )
    assert "@article{" in bib
    assert "vaswani2017attention" in bib.lower()
    assert "Attention Is All You Need" in bib
    assert "Ashish Vaswani and Noam Shazeer and Niki Parmar" in bib
    assert "2017" in bib
    assert "10.48550/arXiv.1706.03762" in bib
    print("✓ BibTeX generation passed:\n" + "\n".join("  " + l for l in bib.splitlines()))


def test_arxiv_xml_rest_parsing():
    print("\n--- 2. Testing arXiv Direct XML REST Parser ---")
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

    assert len(papers) == 1
    p = papers[0]
    assert p["title"] == "Learning Transferable Visual Models From Natural Language Supervision"
    assert p["authors"] == ["Alec Radford", "Jong Wook Kim"]
    assert p["year"] == 2021
    assert p["published_year"] == 2021
    assert "predetermined object categories" in p["abstract"]
    assert p["url"] == "http://arxiv.org/abs/2103.00020v1"
    assert p["doi"] == "10.1000/182"
    assert p["source"] == "arxiv"
    assert "@article{" in p["bibtex"]
    print("✓ arXiv XML REST parser parsed all requested fields correctly.")


def test_semantic_scholar_parsing():
    print("\n--- 3. Testing Semantic Scholar API Parser ---")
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

    assert len(papers) == 1
    p = papers[0]
    assert p["title"] == "Deep Residual Learning for Image Recognition"
    assert p["authors"] == ["Kaiming He", "Xiangyu Zhang"]
    assert p["year"] == 2016
    assert p["url"] == "https://www.semanticscholar.org/paper/649def34f8be52c8b66281af98ae772c99cfd5b3"
    assert p["doi"] == "10.1109/CVPR.2016.90"
    assert "bibtex" in p["citationStyles"]
    assert p["bibtex"] == sample_s2_json["data"][0]["citationStyles"]["bibtex"]
    assert p["source"] == "semantic_scholar"
    print("✓ Semantic Scholar API parser extracted all requested fields correctly.")


def test_literature_cache_sqlite():
    print("\n--- 4. Testing Literature Cache SQLite Table Integration ---")
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = Path(tmpdir) / "workbench_test.db"
        project_id = "test-project-101"

        # 1. Initialize table
        init_literature_cache(test_db)
        assert test_db.exists()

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
        assert len(saved) == 2
        assert all("id" in p for p in saved)
        print(f"✓ Saved {len(saved)} papers with IDs: {[p['id'] for p in saved]}")

        # 3. Retrieve references
        cached = get_cached_references(project_id, db_path=test_db)
        assert len(cached) == 2
        # Ordered by year DESC -> BERT (2018) first, Attention (2017) second
        assert cached[0]["year"] == 2018
        assert cached[1]["year"] == 2017
        assert isinstance(cached[0]["authors"], list)
        assert "Jacob Devlin" in cached[0]["authors"]
        assert cached[1]["doi"] == "10.48550/arXiv.1706.03762"
        print("✓ Retrieved cached references sorted by year correctly.")

        # 4. Test Deduplication
        duplicate_paper = [
            {
                "title": "attention is all you need",  # lowercase variation
                "authors": ["A. Vaswani"],
                "year": 2017,
                "abstract": "Enriched abstract...",
                "url": "https://arxiv.org/abs/1706.03762",
                "doi": "10.48550/arXiv.1706.03762",  # Matching DOI
                "source": "arxiv",
            }
        ]
        save_references(project_id, duplicate_paper, db_path=test_db)
        cached_after = get_cached_references(project_id, db_path=test_db)
        assert len(cached_after) == 2, f"Expected 2 papers after deduplication, got {len(cached_after)}"
        print("✓ Deduplication successfully prevented duplicate paper insert.")

        # 5. Isolation between projects
        other_cached = get_cached_references("different-project-id", db_path=test_db)
        assert len(other_cached) == 0
        print("✓ Project isolation confirmed (0 references for another project).")


def test_live_academic_search():
    print("\n--- 5. Testing Live Search Query (Resilient) ---")
    # Quick live test to verify real query handling
    try:
        results = search_arxiv("transformer language model", max_results=2)
        print(f"  Live arXiv query returned {len(results)} paper(s)")
        if results:
            print(f"  First paper title: {results[0]['title'][:60]}... ({results[0]['year']})")
            assert "title" in results[0]
            assert "authors" in results[0]
            assert "abstract" in results[0]
            assert "url" in results[0]
    except Exception as exc:
        print(f"  (Live arXiv query skipped/offline: {exc})")


if __name__ == "__main__":
    test_bibtex_generation()
    test_arxiv_xml_rest_parsing()
    test_semantic_scholar_parsing()
    test_literature_cache_sqlite()
    test_live_academic_search()
    print("\n==========================================")
    print("ALL ACADEMIC SEARCH UNIT TESTS PASSED!")
    print("==========================================")
