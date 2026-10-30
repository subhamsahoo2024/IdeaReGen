"""
End-to-End Verification Suite for Phase 5 Document Synthesis Engine Refactor.

Validates the 3 User Verification Steps:
1. Prompt Leakage Check:
   - Section V (Conclusion) and Executive Summary contain NO lines beginning with '>'
   - NO strings containing 'Harvested Project Specifications' or 'Grounded System Specifications'.
2. Physics & Numbers Check:
   - Flight time (18-22 min), battery (6S 5200 mAh / 115.4 Wh), hover draw (240 W),
     total nominal power (265 W), and Jetson model (Orin Nano 8GB) are consistent across sections.
3. Citation & LaTeX Check:
   - references.bib contains valid BibTeX entries.
   - All \\cite{...} tokens resolve to valid BibTeX keys without loose [ref] placeholders.
   - Math formulas render without corrupted environments ('beginaligned', 'odot', 'boldsymbol', '\\Box', 'P_{\\_}c').
   - Abstract contains NO tables, footnotes, or citation tags.
"""

import os
import re
import sys
import unittest
from pathlib import Path

# Add backend directory to sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.core.config import DB_PATH
from app.core.project_spec import CANONICAL_SYSTEM_SPEC, format_canonical_spec_prompt
from app.core.storage import ensure_project_storage
from app.schemas.ieee_paper import IEEEConfiguration, IEEESectionSpec
from app.schemas.report import ChapterSpec, ReportConfiguration
from app.services.content_sanitizer import sanitize_academic_text
from app.services.ieee_generator import (
    _generate_bibtex_file,
    _generate_resilient_ieee_scaffold,
    _get_permitted_citation_keys,
    _stitch_ieee_latex,
)
from app.services.ieee_planner import IEEE_DRAFTING_GUARDRAILS, get_ieee_section_plan
from app.services.report_generator import (
    _generate_resilient_chapter_scaffold,
)
from app.services.report_planner import REPORT_DRAFTING_GUARDRAILS, generate_report_plan

TEST_PROJECT_ID = "edb6b61f-f1a0-43db-945d-8fd0049f86a4"


class TestContentSanitizer(unittest.TestCase):
    """Verifies that sanitize_academic_text eliminates all leakage, corruptions, and loose tokens."""

    def test_strip_prompt_leakage_and_blockquotes(self):
        leaked_input = (
            "> Leaked system prompt blockquote\n"
            "> Another blockquote line\n"
            "Grounded System Specifications:\n"
            "Harvested Project Specifications: 500mAh pack\n"
            "Project context for Autonomous Drone: data\n"
            "Research context for System Architecture: data\n"
            "This is genuine academic prose.\n"
        )
        cleaned = sanitize_academic_text(leaked_input)
        self.assertNotIn("> Leaked system prompt", cleaned)
        self.assertNotIn("Grounded System Specifications", cleaned)
        self.assertNotIn("Harvested Project Specifications", cleaned)
        self.assertNotIn("Project context for", cleaned)
        self.assertNotIn("Research context for", cleaned)
        self.assertIn("This is genuine academic prose.", cleaned)

    def test_fix_math_syntax_corruptions(self):
        corrupted_math = (
            "We formulate beginaligned P_c = 1 - \\prod p_i endaligned.\n"
            "Features are fused via F_fused = W_a [F_thermal odot F_rgb] boldsymbol W_v.\n"
            "Let x \\Box \\mathcal{P} denote membership.\n"
            "Power consumption is P_{\\_}c(t) and processing delay is T_{\\_}proc."
        )
        cleaned = sanitize_academic_text(corrupted_math)
        self.assertNotIn("beginaligned", cleaned)
        self.assertIn(r"\begin{aligned}", cleaned)
        self.assertNotIn("endaligned", cleaned)
        self.assertIn(r"\end{aligned}", cleaned)
        self.assertNotIn("odot", cleaned.replace(r"\odot", ""))
        self.assertIn(r"\odot", cleaned)
        self.assertNotIn("boldsymbol", cleaned.replace(r"\boldsymbol", ""))
        self.assertIn(r"\boldsymbol", cleaned)
        self.assertNotIn(r"\Box", cleaned)
        self.assertIn(r"\in", cleaned)
        self.assertNotIn(r"P_{\_}c", cleaned)
        self.assertIn("P_c", cleaned)
        self.assertNotIn(r"T_{\_}proc", cleaned)
        self.assertIn(r"T_{\text{proc}}", cleaned)

    def test_clean_loose_placeholders_and_citations(self):
        dirty_text = (
            "Previous models [ref] and \\cite{ref} had limitations [smith2020surveillan\n"
            "Valid citations like \\cite{zhao2023drone} must remain.\n"
            "[Insert diagram here] should be cleaned."
        )
        cleaned = sanitize_academic_text(dirty_text)
        self.assertNotIn("[ref]", cleaned)
        self.assertNotIn(r"\cite{ref}", cleaned)
        self.assertNotIn("[smith2020surveillan", cleaned)
        self.assertNotIn("[Insert diagram here]", cleaned)
        self.assertIn(r"\cite{zhao2023drone}", cleaned)

    def test_abstract_specific_restrictions(self):
        abstract_with_forbidden_elements = (
            "Abstract text begins here with key quantitative findings.\n\n"
            "| Metric | Value |\n|---|---|\n| Latency | 28 ms |\n\n"
            "We cite baseline \\cite{gke2020tracking}.\n"
            "**Index Terms**—Drones, robotics, edge AI."
        )
        cleaned = sanitize_academic_text(abstract_with_forbidden_elements, is_abstract=True)
        self.assertNotIn("| Metric | Value |", cleaned)
        self.assertNotIn(r"\cite{gke2020tracking}", cleaned)
        self.assertIn("Abstract text begins here", cleaned)
        self.assertIn("**Index Terms**", cleaned)


class TestCanonicalHardwareSpecs(unittest.TestCase):
    """Verifies single source of truth for canonical hardware and physics."""

    def test_canonical_spec_fields(self):
        self.assertEqual(CANONICAL_SYSTEM_SPEC["airframe"], "Custom 450mm Carbon-Fiber Quadrotor (All-Up Weight: 1.85 kg)")
        self.assertEqual(CANONICAL_SYSTEM_SPEC["propulsion_hover_power"], "240 W (hovering at nominal payload)")
        self.assertEqual(CANONICAL_SYSTEM_SPEC["avionics_power"], "25 W (flight controller + sensors + Jetson module)")
        self.assertEqual(CANONICAL_SYSTEM_SPEC["total_nominal_power"], "265 W")
        self.assertEqual(CANONICAL_SYSTEM_SPEC["battery_pack"], "6S1P Li-Po 5200 mAh (22.2 V nominal, 115.4 Wh, 580 g)")
        self.assertEqual(CANONICAL_SYSTEM_SPEC["endurance_flight_time"], "18 to 22 minutes (with 20% reserve threshold)")
        self.assertIn("Jetson Orin Nano 8GB", CANONICAL_SYSTEM_SPEC["onboard_compute"])
        self.assertIn("Pixhawk 6C", CANONICAL_SYSTEM_SPEC["flight_controller"])
        self.assertIn("FLIR Lepton 3.5", CANONICAL_SYSTEM_SPEC["sensor_suite"]["thermal_camera"])
        self.assertIn("Sony IMX586", CANONICAL_SYSTEM_SPEC["sensor_suite"]["rgb_camera"])
        self.assertIn("ESP32-S3", CANONICAL_SYSTEM_SPEC["mesh_networking"]["radio_hardware"])

    def test_format_canonical_spec_prompt_forbids_hallucinations(self):
        prompt = format_canonical_spec_prompt()
        self.assertIn("CANONICAL HARDWARE & OPERATIONAL BASELINE", prompt)
        self.assertIn("Strictly FORBIDDEN to introduce conflicting hardware", prompt)
        self.assertIn("DJI Matrice 300", prompt)
        self.assertIn("2S 18650", prompt)
        self.assertIn("AGX Xavier", prompt)
        self.assertIn("500mAh", prompt)


class TestPromptLeakageAndConsistency(unittest.TestCase):
    """Step 1 & Step 2: Prompt Leakage and Physics Numbers Verification."""

    def test_section_v_conclusion_leakage_and_physics(self):
        spec = IEEESectionSpec(
            section_id="conclusion",
            title="V. Conclusion & Future Directions",
            target_words=300,
            context_query="conclusion",
        )
        scaffold = _generate_resilient_ieee_scaffold(
            spec=spec,
            proj_title="Autonomous Perimeter Surveillance System",
            context="System evaluation metrics and final outcomes.",
            author_name="Research Team",
            affiliation="Autonomous Lab",
        )
        cleaned = sanitize_academic_text(scaffold)

        # 1. Prompt Leakage Check:
        for line in cleaned.splitlines():
            self.assertFalse(line.startswith(">"), f"Found line starting with '>': {line}")
        self.assertNotIn("Harvested Project Specifications", cleaned)
        self.assertNotIn("Grounded System Specifications", cleaned)

        # 2. Physics & Numbers Check:
        self.assertIn("450mm", cleaned)
        self.assertIn("1.85 kg", cleaned)
        self.assertIn("Orin Nano 8GB", cleaned)
        self.assertIn("265 W", cleaned)
        self.assertIn("5200 mAh", cleaned)

    def test_executive_summary_leakage_and_physics(self):
        spec = ChapterSpec(
            chapter_id="executive_summary",
            title="Executive Summary & System Objectives",
            target_words=350,
            context_query="executive summary",
        )
        scaffold = _generate_resilient_chapter_scaffold(
            spec=spec,
            proj_title="Autonomous Perimeter Surveillance System",
            context="Executive summary and system specifications.",
        )
        cleaned = sanitize_academic_text(scaffold, is_abstract=True)

        # 1. Prompt Leakage Check:
        for line in cleaned.splitlines():
            self.assertFalse(line.startswith(">"), f"Found line starting with '>': {line}")
        self.assertNotIn("Harvested Project Specifications", cleaned)
        self.assertNotIn("Grounded System Specifications", cleaned)

        # 2. Physics & Numbers Check:
        self.assertIn("450mm", cleaned)
        self.assertIn("1.85 kg", cleaned)
        self.assertIn("265 W", cleaned)
        self.assertIn("5200 mAh", cleaned)
        self.assertIn("18 to 22 minutes", cleaned)


class TestCitationAndBibtexResolution(unittest.TestCase):
    """Step 3: Citation & LaTeX Verification."""

    def test_bibtex_generation_and_citation_resolution(self):
        _, output_dir = ensure_project_storage(TEST_PROJECT_ID)
        bib_path = output_dir / "references.bib"
        generated_bib = _generate_bibtex_file(TEST_PROJECT_ID, bib_path)

        self.assertTrue(generated_bib.exists())
        with open(generated_bib, "r", encoding="utf-8") as f:
            bib_content = f.read()

        # Extract citation keys defined in .bib file
        bib_keys = re.findall(r"@\w+\{([^,]+),", bib_content)
        self.assertGreater(len(bib_keys), 0, "references.bib must contain at least one valid BibTeX entry")

        # Generate Related Work section with explicit permitted keys
        permitted_keys = _get_permitted_citation_keys(TEST_PROJECT_ID)
        spec = IEEESectionSpec(
            section_id="related_work",
            title="II. Related Work & Technology Benchmarking",
            target_words=600,
            context_query="related work",
            requires_citations=True,
        )
        scaffold = _generate_resilient_ieee_scaffold(
            spec=spec,
            proj_title="Autonomous Perimeter Surveillance System",
            context=r"Literature benchmarking.",
            author_name="Research Team",
            affiliation="Autonomous Lab",
            permitted_keys=permitted_keys,
        )
        cleaned = sanitize_academic_text(scaffold)

        # Verify all \cite{...} tokens resolve to keys in references.bib
        cited_keys = re.findall(r"\\cite\{([^}]+)\}", cleaned)
        for key in cited_keys:
            self.assertIn(key, bib_keys, f"Cited key '{key}' not found in references.bib")

        # Confirm no loose [ref] placeholders
        self.assertNotIn("[ref]", cleaned)
        self.assertNotIn(r"\cite{ref}", cleaned)

    def test_latex_document_structure(self):
        _, output_dir = ensure_project_storage(TEST_PROJECT_ID)
        tex_path = output_dir / "test_paper.tex"

        sections = [
            {
                "section_id": "abstract",
                "title": "Abstract & Index Terms",
                "content": (
                    "**Abstract**—This paper presents an autonomous surveillance drone network.\n\n"
                    "**Index Terms**—Autonomy, drones, edge AI."
                ),
            },
            {
                "section_id": "intro",
                "title": "I. Introduction",
                "content": "Autonomous systems require low-latency coordination.",
            },
        ]

        stitched_tex = _stitch_ieee_latex(
            proj_title="Autonomous Perimeter Surveillance",
            sections=sections,
            author_name="Research Team",
            affiliation="Autonomous Lab",
            output_path=tex_path,
        )

        with open(stitched_tex, "r", encoding="utf-8") as f:
            tex_content = f.read()

        # Verify IEEEtran documentclass
        self.assertIn(r"\documentclass[conference]{IEEEtran}", tex_content)
        # Verify clean end of document with BibTeX bibliography
        self.assertIn(r"\bibliographystyle{IEEEtran}", tex_content)
        self.assertIn(r"\bibliography{references}", tex_content)
        self.assertIn(r"\end{document}", tex_content)


if __name__ == "__main__":
    unittest.main()
