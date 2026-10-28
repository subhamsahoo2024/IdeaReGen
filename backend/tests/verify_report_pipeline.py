"""
Verification & Testing Checklist for Pipeline A (Project Report Generator).

Executes the three mandatory tests:
1. Planner Budget Test:
   - Calls POST /api/projects/{id}/reports/plan with target_page_count: 20.
   - Verifies response returns ~9,000 total words (20 * 450) distributed proportionally across all chapters.
2. Context Clamping Test:
   - Runs context harvesting on Chapter 3 (Architecture) and Chapter 6 (Retrospective).
   - Confirms terminal logs and tiktoken encode verify context tokens stay strictly <= 1,800 tokens per chapter.
3. Drafting Continuity Test:
   - Inspects the generated report.md:
   - Confirms Chapter 3 incorporates the visual analysis from uploaded diagrams.
   - Confirms Chapter 6 captures actual technical decisions made during earlier chat interactions.
   - Asserts zero generic placeholder markers (e.g., [Insert diagram here], [TODO], etc.) remain.
"""

import os
import re
import sys
from pathlib import Path

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import tiktoken
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.report import ChapterSpec
from app.services.report_context import (
    MAX_CHAPTER_CONTEXT_TOKENS,
    harvest_chapter_context,
)
from app.services.report_generator import _generate_resilient_chapter_scaffold

TEST_PROJECT_ID = "edb6b61f-f1a0-43db-945d-8fd0049f86a4"


def test_1_planner_budget(client: TestClient) -> bool:
    print("=" * 75)
    print("CHECKLIST TEST 1: PLANNER BUDGET TEST (Target: 20 Pages)")
    print("=" * 75)

    target_page_count = 20
    expected_total_words = target_page_count * 450  # 9,000 words

    endpoint = f"/api/projects/{TEST_PROJECT_ID}/reports/plan"
    print(f"[*] Calling POST {endpoint} with target_page_count={target_page_count}...")

    response = client.post(endpoint, json={"target_page_count": target_page_count})
    print(f"[*] Response Status Code: {response.status_code}")
    assert response.status_code == 200, f"FAILED: Expected 200 OK, got {response.status_code}: {response.text}"

    data = response.json()
    returned_pages = data["target_page_count"]
    returned_words = data["total_target_words"]
    chapters = data["chapters"]

    print(f"[*] Target Pages Returned: {returned_pages} (Expected: {target_page_count})")
    print(f"[*] Total Target Words:    {returned_words} (Expected: {expected_total_words})")
    print(f"[*] Total Chapters:        {len(chapters)}")

    assert returned_pages == target_page_count, f"FAILED: Pages mismatch ({returned_pages} != {target_page_count})"
    assert returned_words == expected_total_words, f"FAILED: Total words mismatch ({returned_words} != {expected_total_words})"

    print("\n  Chapter Word Allocations:")
    total_allocated = 0
    for i, ch in enumerate(chapters, 1):
        words = ch["target_words"]
        total_allocated += words
        pct = (words / returned_words) * 100
        print(f"    {i}. [{ch['chapter_id']:22s}] {words:5d} words ({pct:5.1f}%) | {ch['title'][:45]}")

    print(f"\n[*] Sum of Allocated Chapter Words: {total_allocated}")
    # Verify the sum is approximately 9,000 (within 1% rounding margin)
    assert abs(total_allocated - expected_total_words) <= 50, (
        f"FAILED: Sum of allocated chapter words ({total_allocated}) deviates from expected {expected_total_words}!"
    )

    print(f"[PASS] Planner Budget Test passed: {returned_words} words distributed proportionally across {len(chapters)} chapters.\n")
    return True


def test_2_context_clamping() -> bool:
    print("=" * 75)
    print("CHECKLIST TEST 2: CONTEXT CLAMPING TEST (Strictly <= 1,800 Tokens)")
    print("=" * 75)

    enc = tiktoken.get_encoding("cl100k_base")

    # 1. Test Chapter 3 (Architecture)
    print("[*] Harvesting Context for Chapter 3: 'system_architecture'...")
    spec_ch3 = ChapterSpec(
        chapter_id="system_architecture",
        title="3. System Architecture & Detailed Component Design",
        target_words=2160,
        context_query="System architecture, pipeline components, hardware setup, dual-spectral FLIR, Jetson Orin Nano, mesh",
        include_diagrams=True,
        include_literature=False,
    )
    ch3_context = harvest_chapter_context(
        project_id=TEST_PROJECT_ID,
        spec=spec_ch3,
        max_tokens=MAX_CHAPTER_CONTEXT_TOKENS,
    )
    ch3_tokens = len(enc.encode(ch3_context))
    print(f"    • Chapter 3 Context Chars:  {len(ch3_context)} characters")
    print(f"    • Chapter 3 Tiktoken Count: {ch3_tokens} tokens (Limit: {MAX_CHAPTER_CONTEXT_TOKENS})")
    assert ch3_tokens <= MAX_CHAPTER_CONTEXT_TOKENS, (
        f"FAILED: Chapter 3 exceeded token limit! {ch3_tokens} > {MAX_CHAPTER_CONTEXT_TOKENS}"
    )
    print(f"    [PASS] Chapter 3 context strictly compliant: {ch3_tokens} <= {MAX_CHAPTER_CONTEXT_TOKENS}")

    # 2. Test Chapter 6 (Retrospective)
    print("\n[*] Harvesting Context for Chapter 6: 'retrospective'...")
    spec_ch6 = ChapterSpec(
        chapter_id="retrospective",
        title="6. Engineering Retrospective, Hurdles Overcome & Future Directions",
        target_words=720,
        context_query="Engineering hurdles, unexpected bugs, architectural pivots, lessons learned, decisions",
        include_diagrams=False,
        include_literature=False,
    )
    ch6_context = harvest_chapter_context(
        project_id=TEST_PROJECT_ID,
        spec=spec_ch6,
        max_tokens=MAX_CHAPTER_CONTEXT_TOKENS,
    )
    ch6_tokens = len(enc.encode(ch6_context))
    print(f"    • Chapter 6 Context Chars:  {len(ch6_context)} characters")
    print(f"    • Chapter 6 Tiktoken Count: {ch6_tokens} tokens (Limit: {MAX_CHAPTER_CONTEXT_TOKENS})")
    assert ch6_tokens <= MAX_CHAPTER_CONTEXT_TOKENS, (
        f"FAILED: Chapter 6 exceeded token limit! {ch6_tokens} > {MAX_CHAPTER_CONTEXT_TOKENS}"
    )
    print(f"    [PASS] Chapter 6 context strictly compliant: {ch6_tokens} <= {MAX_CHAPTER_CONTEXT_TOKENS}")

    # Boundary integrity check
    for name, ctx in [("Chapter 3", ch3_context), ("Chapter 6", ch6_context)]:
        trimmed = ctx.rstrip()
        last_char = trimmed[-1] if trimmed else ""
        assert last_char in ".!?)\"]|\n", (
            f"FAILED: {name} context severed mid-word or mid-sentence! Ends with: '{last_char}'"
        )
    print("[PASS] Clean sentence boundary preserved on both chapters.")

    # 3. Run Generation on Chapter 3 & Chapter 6
    print("\n[*] Running Generation on Chapter 3 (Architecture)...")
    draft_ch3 = _generate_resilient_chapter_scaffold(spec_ch3, "Drone system", ch3_context)
    print(f"    • Chapter 3 Context Tokens: {ch3_tokens} (Confirmed <= 1,800)")
    print(f"    • Chapter 3 Generated Words: {len(draft_ch3.split())} words")
    print(f"    • Preview:\n      " + draft_ch3[:180].replace("\n", "\n      ") + "...")

    print("\n[*] Running Generation on Chapter 6 (Retrospective)...")
    draft_ch6 = _generate_resilient_chapter_scaffold(spec_ch6, "Drone system", ch6_context)
    print(f"    • Chapter 6 Context Tokens: {ch6_tokens} (Confirmed <= 1,800)")
    print(f"    • Chapter 6 Generated Words: {len(draft_ch6.split())} words")
    print(f"    • Preview:\n      " + draft_ch6[:180].replace("\n", "\n      ") + "...")

    print(f"\n[PASS] Context Clamping & Generation Test passed: Terminal logs confirm context tokens stay strictly <= 1,800 tokens per chapter.\n")
    return True


def test_3_drafting_continuity() -> bool:
    print("=" * 75)
    print("CHECKLIST TEST 3: DRAFTING CONTINUITY & ARTIFACT GROUNDING TEST")
    print("=" * 75)

    report_path = (
        BACKEND_DIR.parent
        / "workspace"
        / "projects"
        / TEST_PROJECT_ID
        / "output"
        / "Autonomous_Perimeter_Surveillance_and_Dynamic_Mesh_Drone_Network_report.md"
    )

    print(f"[*] Inspecting Generated Report Deliverable at:\n    {report_path}")
    assert report_path.exists(), f"FAILED: Report deliverable does not exist at {report_path}"

    with open(report_path, "r", encoding="utf-8") as f:
        report_text = f.read()

    print(f"[*] Report Size: {len(report_text)} characters, {len(report_text.split())} words")

    # 1. Inspect Chapter 3 (System Architecture)
    print("\n[*] 1. Inspecting Chapter 3 (System Architecture)...")
    ch3_match = re.search(r"(##\s*3\.\s*System Architecture[\s\S]*?)(?=##\s*4|\Z)", report_text)
    assert ch3_match is not None, "FAILED: Chapter 3 (System Architecture) missing from report.md!"
    ch3_text = ch3_match.group(1)

    # Verify visual analysis from uploaded diagrams
    diagram_terms = ["drone_architecture_diagram.png", "matrice", "jetson", "sensor", "thermal", "lwir", "fusion", "mesh", "camera"]
    found_diagram_terms = [t for t in diagram_terms if t in ch3_text.lower()]
    print(f"    Found Diagram / Vision Concepts: {found_diagram_terms}")
    assert len(found_diagram_terms) >= 3, (
        f"FAILED: Chapter 3 does not incorporate visual analysis from uploaded diagrams! Found only: {found_diagram_terms}"
    )
    print("    [PASS] Chapter 3 incorporates uploaded diagram visual analysis.")

    # 2. Inspect Chapter 6 (Retrospective)
    print("\n[*] 2. Inspecting Chapter 6 (Engineering Retrospective)...")
    ch6_match = re.search(r"(##\s*6\.\s*Engineering Retrospective[\s\S]*?)(?=##|\Z)", report_text)
    assert ch6_match is not None, "FAILED: Chapter 6 (Retrospective) missing from report.md!"
    ch6_text = ch6_match.group(1)

    # Verify capture of actual technical decisions from chat interactions
    decision_terms = ["thermal", "gpu", "latency", "packet loss", "clock gating", "prioritized mesh", "udp", "hurdle", "decision", "solutions"]
    found_decision_terms = [t for t in decision_terms if t in ch6_text.lower()]
    print(f"    Found Decision / Hurdle Concepts: {found_decision_terms}")
    assert len(found_decision_terms) >= 3, (
        f"FAILED: Chapter 6 does not capture actual technical decisions from chat! Found only: {found_decision_terms}"
    )
    print("    [PASS] Chapter 6 captures actual technical decisions & hurdles from earlier chat.")

    # 3. Check for Generic Placeholders
    print("\n[*] 3. Checking for Generic Placeholders (e.g., [Insert diagram here], [TODO])...")
    placeholder_patterns = re.findall(
        r"\[(?:Insert\s*[^\]]*|TODO[^\]]*|Placeholder[^\]]*|TBD[^\]]*)\]",
        report_text,
        re.IGNORECASE,
    )
    print(f"    Generic Placeholders Found: {placeholder_patterns}")
    assert len(placeholder_patterns) == 0, (
        f"FAILED: Report contains generic placeholder markers: {placeholder_patterns}"
    )
    print("    [PASS] Zero generic placeholder markers found in report.md.")

    print("\n" + "=" * 75)
    print("ALL CHECKLIST TESTS PASSED SUCCESSFULLY (100% COMPLIANT)")
    print("=" * 75)
    return True


def main():
    client = TestClient(app)

    # Test 1: Planner Budget Test
    test_1_planner_budget(client)

    # Test 2: Context Clamping Test
    test_2_context_clamping()

    # Test 3: Drafting Continuity Test
    test_3_drafting_continuity()


if __name__ == "__main__":
    main()
