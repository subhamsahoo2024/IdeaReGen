"""
Automated Test for Phase 6: Dual Compilation & Export Engine (IEEE Research Paper)
Tests:
1. Jinja2 template rendering with official IEEEtran template
2. Tectonic local LaTeX compilation to 2-column research paper PDF
3. Pandoc + python-docx compilation to styled 2-column Word document (.docx)
4. Inspection of generated artifacts
"""

import os
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.binaries import get_compiler_diagnostics
from app.export.compiler import compile_dual_deliverables

SAMPLE_IEEE_MD = r"""# Autonomous Perimeter Surveillance and Dynamic Mesh Drone Network

## Abstract
This paper introduces an autonomous aerial perimeter surveillance network integrating dual-spectral LWIR/RGB sensor fusion and decentralized flying ad-hoc networking (FANET). Each micro-UAV executes edge-AI inference for human and vehicle detection at 30 fps with guaranteed latency bounds. **Index Terms**—Micro-UAVs, decentralized control, sensor fusion, flying ad-hoc networks, edge intelligence.

## I. Introduction
Perimeter surveillance across vast or rugged frontiers demands persistent coverage, robust communications, and distributed fault tolerance. The composite optimization objective for Multi-Objective Model-Predictive Control (MO-MPC) is formalized as:

\begin{equation}
J = \int_0^T \left( \|\mathbf{p}(t) - \mathbf{p}_{\text{target}}\|^2 + \lambda \|\mathbf{u}(t)\|^2 \right) dt
\end{equation}

where $\mathbf{p}(t) \in \mathbb{R}^3$ denotes the spatial position and $\mathbf{u}(t) \in \mathbb{R}^3$ represents the actuation vector.

## II. Benchmark Results & Comparative Analysis
The experimental benchmark compares the proposed dual-spectral mesh platform against representative baseline systems:

| Baseline / System | Architecture & Hardware | Power Draw | Perception Mode | Latency (ms) |
| :--- | :--- | :--- | :--- | :--- |
| **Proposed System** | Dual-band ESP32-S3 mesh + Jetson Orin Nano | 8 W | LWIR + 4K RGB (fusion) | < 20 ms |
| Centralized WiFi | CPU server + single-band Wi-Fi | 5 W | RGB only | ~ 150 ms |
| PX4 Baseline | Generic SBC + PX4 flight stack | 6 W | RGB + optional depth | ~ 45 ms |
| EdgeFaaS Node | Modular distributed runtime | 10 W | Mixed RGB + LiDAR | 30-70 ms |

The detection safety metric across all agents is bounded by:

$$
\mathcal{S}(t) = \min_{i \in \mathcal{P}} \|\mathbf{p}_i(t) - \mathbf{p}_{\text{drone}}(t)\| \ge d_{\text{safe}}
$$

enforcing strict boundary clearance under severe environmental disturbances.

## III. Conclusion & Future Extensions
The proposed autonomous perimeter monitoring network demonstrates persistent sensing and resilient mesh connectivity under edge power constraints.
"""


class TestTectonicIEEE(unittest.TestCase):
    """Test suite for IEEE format paper dual PDF/DOCX compilation."""

    def test_ieee_dual_compilation(self):
        out_dir = BACKEND_DIR / "tests" / "test_output" / "phase6_verify"
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_title = "ieee_autonomous_surveillance"

        results = compile_dual_deliverables(
            content=SAMPLE_IEEE_MD,
            doc_type="ieee",
            title="Autonomous Perimeter Surveillance and Dynamic Mesh Drone Network",
            output_dir=out_dir,
            safe_title=safe_title,
        )

        # 1. Verify PDF
        pdf_path = results.get("pdf", (None, 0))[0]
        self.assertIsNotNone(pdf_path)
        self.assertTrue(pdf_path.exists())
        self.assertGreater(pdf_path.stat().st_size, 1000)

        import fitz
        doc = fitz.open(str(pdf_path))
        self.assertGreaterEqual(len(doc), 1)
        text_p1 = doc[0].get_text()
        self.assertIn("Autonomous Perimeter Surveillance", text_p1)
        self.assertIn("Index Terms", text_p1)
        self.assertTrue("Benchmark Results" in text_p1 or "Introduction" in text_p1)
        doc.close()

        # 2. Verify DOCX
        docx_path = results.get("docx", (None, 0))[0]
        self.assertIsNotNone(docx_path)
        self.assertTrue(docx_path.exists())
        self.assertGreater(docx_path.stat().st_size, 5000)

        from docx import Document
        word_doc = Document(str(docx_path))
        self.assertGreater(len(word_doc.paragraphs), 5)
        self.assertGreaterEqual(len(word_doc.tables), 1)

        sec = word_doc.sections[0]
        cols = sec._sectPr.xpath('./w:cols')
        has_2_cols = cols and cols[0].get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}num") == "2"
        self.assertTrue(has_2_cols)


if __name__ == "__main__":
    unittest.main()
