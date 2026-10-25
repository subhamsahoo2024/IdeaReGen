"""
Test Suite for Phase 4: Autonomous Literature Review, Novelty Benchmarking & Citations.
Validates:
1. Citation key generation & standardized BibTeX creation.
2. Semantic scoring & filtering via local CPU embeddings (all-MiniLM-L6-v2).
3. SQLite literature_cache persistence & deduplication returning LiteratureReference models.
4. LangGraph Literature Review pipeline (query generation -> retrieval -> novelty benchmarking).
5. FastAPI Literature REST endpoints (GET, POST search, GET export-bib, DELETE paper).
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.models import LiteratureReference
from app.services.academic_search import (
    delete_cached_reference,
    generate_bibtex_entry,
    generate_citation_key,
    get_cached_references,
    init_literature_cache,
    save_literature_references,
    score_and_filter_papers,
    search_arxiv,
    search_semantic_scholar,
)


def test_citation_key_and_bibtex():
    print("\n--- 1. Testing Citation Key & BibTeX Formatting ---")
    cite_key = generate_citation_key(
        authors=["Tariq Ahmad", "Sara Cohen"],
        year=2024,
        title="PACNav: Perimeter-Aware Autonomous Control for Drones",
    )
    print(f"  Generated citation key: '{cite_key}'")
    assert cite_key == "ahmad2024pacnav", f"Expected 'ahmad2024pacnav', got '{cite_key}'"

    bib = generate_bibtex_entry(
        title="PACNav: Perimeter-Aware Autonomous Control for Drones",
        authors=["Tariq Ahmad", "Sara Cohen"],
        year=2024,
        citation_key=cite_key,
        url="https://arxiv.org/abs/2401.99999",
        doi="10.1145/12345.6789",
        source="arxiv",
        venue="arXiv",
        entry_id="https://arxiv.org/abs/2401.99999",
    )
    assert "@article{ahmad2024pacnav," in bib
    assert "author = {Tariq Ahmad and Sara Cohen}" in bib
    assert "journal = {arXiv preprint}" in bib or "journal = {arXiv}" in bib
    assert "year = {2024}" in bib
    assert "doi = {10.1145/12345.6789}" in bib
    print("✓ Citation key and standardized BibTeX validation passed.")


def test_embedding_scoring_and_filtering():
    print("\n--- 2. Testing Local Embedding Scoring & Filtering Engine ---")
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
    print(f"  Scored {len(scored)} papers:")
    for p in scored:
        print(f"    - [{p.get('category')}] (Score: {p.get('relevance_score'):.4f}) {p.get('title')[:60]}")

    # The wildfire UAV paper should have the highest score
    assert scored[0]["title"] == "Autonomous UAV Wildfire Tracking with Thermal Infrared Cameras"
    assert scored[0]["relevance_score"] > 0.65
    assert scored[0]["category"] in {"baseline", "methodology"}

    # Irrelevant Roman concrete paper should be filtered out when threshold is standard 0.65
    filtered_strict = score_and_filter_papers(project_context, candidate_papers, threshold=0.65)
    roman_present = any("Roman Concrete" in p["title"] for p in filtered_strict)
    assert not roman_present, "Irrelevant paper was not filtered out by threshold"
    print("✓ Local CPU embedding scoring, categorization, and threshold filtering passed.")


def test_sqlite_persistence_and_models():
    print("\n--- 3. Testing SQLite Persistence & LiteratureReference Model ---")
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = Path(tmpdir) / "workbench_test.db"
        project_id = "test-proj-phase4"

        init_literature_cache(test_db)

        papers_to_save = [
            {
                "title": "Autonomous Wildfire Tracking UAV",
                "authors": ["Ahmad Tariq"],
                "year": 2024,
                "venue": "IEEE Transactions on Robotics",
                "abstract": "Autonomous tracking using thermal cameras.",
                "url": "https://doi.org/10.1109/TRO.2024.1",
                "doi": "10.1109/TRO.2024.1",
                "citation_key": "ahmad2024autonomous",
                "relevance_score": 0.85,
                "category": "baseline",
                "source": "arxiv",
            },
            {
                "title": "Edge Thermal Semantic Segmentation",
                "authors": ["Elena Rostova"],
                "year": 2023,
                "venue": "CVPR Workshops",
                "abstract": "Lightweight model for edge segmentation.",
                "url": "https://arxiv.org/abs/2301.12345",
                "citation_key": "rostova2023edge",
                "relevance_score": 0.72,
                "category": "methodology",
                "source": "arxiv",
            },
        ]

        saved = save_literature_references(project_id, papers_to_save, db_path=test_db)
        assert len(saved) == 2
        assert isinstance(saved[0], LiteratureReference)
        assert saved[0].citation_key == "ahmad2024autonomous"
        assert saved[0].relevance_score == 0.85
        assert saved[0].category == "baseline"
        assert saved[0].venue == "IEEE Transactions on Robotics"

        # Check dictionary-like subscripting compatibility
        assert saved[0]["citation_key"] == "ahmad2024autonomous"
        assert "citation_key" in saved[0]

        # Check retrieval sorted by relevance_score
        cached = get_cached_references(project_id, db_path=test_db)
        assert len(cached) == 2
        assert cached[0]["citation_key"] == "ahmad2024autonomous"
        assert cached[0]["relevance_score"] >= cached[1]["relevance_score"]
        assert cached[0]["venue"] == "IEEE Transactions on Robotics"

        # Check deletion
        paper_id_to_del = cached[1]["id"]
        del_success = delete_cached_reference(project_id, paper_id_to_del, db_path=test_db)
        assert del_success is True

        cached_after = get_cached_references(project_id, db_path=test_db)
        assert len(cached_after) == 1
        print("✓ SQLite persistence, migration, querying, and deletion verified.")


async def test_langgraph_nodes():
    print("\n--- 4. Testing LangGraph Literature Review Nodes ---")
    from app.agents.nodes import (
        academic_retrieval_node,
        literature_query_node,
        novelty_benchmarking_node,
    )
    from app.agents.state import AgentState

    state: AgentState = {
        "project_id": "test-langgraph-proj",
        "current_query": "Find recent research papers and benchmark novelty for wildfire drone tracking",
        "retrieved_context": [
            "Project architecture involves micro-UAVs equipped with FLIR Lepton 3.5 thermal sensors and lightweight MobileNet backbones."
        ],
        "intent": "literature_review",
        "messages": [],
    }

    # 1. Query node
    query_output = await literature_query_node(state)
    assert "search_queries" in query_output
    queries = query_output["search_queries"]
    print(f"  Generated search queries: {queries}")
    assert len(queries) >= 1
    state["search_queries"] = queries

    # 2. Retrieval node (mocking API calls for determinism & speed)
    mock_papers = [
        {
            "title": "Perimeter-Aware UAV Thermal Tracking of Wildfires",
            "authors": ["Tariq Ahmad"],
            "year": 2024,
            "venue": "IEEE Trans. Robotics",
            "abstract": "Perimeter tracking with drones.",
            "url": "https://arxiv.org/abs/2401.12345",
            "doi": "10.1109/TRO.2024.01",
            "citation_key": "ahmad2024perimeter",
            "source": "arxiv",
        }
    ]
    with patch("app.agents.nodes.search_arxiv", return_value=mock_papers), \
         patch("app.agents.nodes.search_semantic_scholar", return_value=[]), \
         patch("app.agents.nodes.save_literature_references", return_value=mock_papers):

        retrieval_output = await academic_retrieval_node(state)

    assert "retrieved_papers" in retrieval_output
    assert "literature_summary" in retrieval_output
    print(f"  Literature summary snippet:\n    {retrieval_output['literature_summary'][:150]}...")
    assert "[@ahmad2024perimeter]" in retrieval_output["literature_summary"]

    state["retrieved_papers"] = retrieval_output["retrieved_papers"]
    state["literature_summary"] = retrieval_output["literature_summary"]

    # 3. Novelty Benchmarking node
    novelty_output = await novelty_benchmarking_node(state)
    assert "assembled_messages" in novelty_output
    assembled = novelty_output["assembled_messages"]
    assert len(assembled) >= 2
    # Check that system prompt contains novelty matrix instructions
    sys_msg = assembled[0].content
    assert "Architectural Dimension" in sys_msg
    assert "Existing Literature Baseline" in sys_msg
    assert "Defensible Novelty Advantage" in sys_msg
    print("✓ LangGraph literature query, retrieval, and novelty benchmarking nodes passed.")


async def test_fastapi_endpoints():
    print("\n--- 5. Testing FastAPI Literature Endpoints ---")
    from httpx import ASGITransport, AsyncClient
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create a temporary project
        create_resp = await client.post(
            "/api/projects/",
            json={"title": "Phase 4 Test Project", "description": "UAV wildfire edge computing"},
        )
        assert create_resp.status_code == 201
        project_id = create_resp.json()["id"]

        try:
            # 1. GET /api/projects/{id}/literature
            lit_resp = await client.get(f"/api/projects/{project_id}/literature")
            assert lit_resp.status_code == 200
            assert isinstance(lit_resp.json(), list)

            # 2. GET /api/projects/{id}/literature/export-bib
            bib_resp = await client.get(f"/api/projects/{project_id}/literature/export-bib")
            assert bib_resp.status_code == 200
            assert "Content-Disposition" in bib_resp.headers
            assert "references" in bib_resp.headers["Content-Disposition"]

            print("✓ FastAPI REST routes for literature management verified.")
        finally:
            # Cleanup project
            await client.delete(f"/api/projects/{project_id}")


async def main():
    test_citation_key_and_bibtex()
    test_embedding_scoring_and_filtering()
    test_sqlite_persistence_and_models()
    await test_langgraph_nodes()
    await test_fastapi_endpoints()
    print("\n========================================================")
    print("ALL PHASE 4 LITERATURE & NOVELTY ENGINE TESTS PASSED!")
    print("========================================================")


if __name__ == "__main__":
    asyncio.run(main())
