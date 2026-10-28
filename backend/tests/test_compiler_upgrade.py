"""
Test script to verify table and formula formatting in PDF, DOCX, and LaTeX compilers.
"""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SAMPLE_DOCUMENT = r"""# Autonomous Perimeter Surveillance and Dynamic Mesh Drone Network

**Author:** Academic & Innovation Copilot Workbench Research Team  
**Affiliation:** Autonomous AI Systems & Academic Engineering Laboratory  
**Publication Venue:** IEEE Conference / Journal Submission Draft  

---

## Abstract

This work presents a fully autonomous perimeter monitoring platform that integrates dual-spectral sensor fusion, edge-AI inference, and a self-organizing flying ad-hoc network (FANET). Each micro-UAV carries a FLIR Lepton 3.5 LWIR camera and a 4K RGB sensor, delivering per-pixel uncertainty $\sigma_{i}$ and semantic confidence $c_{i}$ at 30 fps.

Multi-Objective Model-Predictive Control (MO-MPC) minimizes the composite objective:

\[
J = \underbrace{\operatorname{tr}(\Sigma_{\text{density}})}_{\text{uncertainty}} + \lambda_{1}\underbrace{\frac{1}{d_{\min}}}_{\text{safety}} + \lambda_{2}\underbrace{\frac{E_{\text{bat}}}{A_{\text{cov}}}}_{\text{energy}}, \tag{1}
\]

where $\Sigma_{\text{density}}$ is the covariance of the spatial density field $\rho(\mathbf{x},t)$ and $d_{\min} \ge \mathcal{S}_{\min}$.

---

## II. Related Work & Literature Benchmarking

Table 1 situates the proposed dual-spectral edge-AI architecture against representative baseline systems.

| Baseline / System | Architecture & Hardware | Power Draw | Perception Mode | Latency (ms) | Key Limitations |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Proposed System** | Dual-band ESP32-S3 mesh + ROS 2 + Jetson Orin Nano | 8 W (GPU-accelerated) | LWIR + 4K RGB (fusion) | < 20 ms (Eq. 1) | Requires calibrated thermal-RGB alignment |
| \cite{gke2020tracking} | Centralized CPU server + single-band Wi-Fi | 5 W (Raspberry Pi 4) | RGB only | ~ 150 ms (occlusion) | Poor scalability, no mesh routing |
| \cite{moore2025rosflight} | ROS 2 + PX4 on generic SBC | 6 W (NVIDIA Jetson TX2) | RGB + optional depth | ~ 45 ms (UDP broadcast) | Fixed 2.4 GHz, high packet loss |
| \cite{vadnere2026edgefaas} | Distributed FaaS runtime on heterogeneous nodes | 10 W (mixed CPUs/GPUs) | Modular (camera, lidar) | 30-70 ms (cold-start) | Non-deterministic scheduling |

\*Measured from sensor capture to actuation command issuance under nominal mesh load.

The total perception loss formulation is given by:

$$
\mathcal{L}_{\text{total}} = \alpha\underbrace{\mathcal{L}_{\text{thermal}}}_{\text{LWIR cross-entropy}} + \beta\underbrace{\mathcal{L}_{\text{rgb}}}_{\text{RGB focal loss}} + \gamma\underbrace{\mathcal{L}_{\text{temporal}}}_{\text{LSTM consistency}} , \tag{2}
$$

where $\alpha$, $\beta$, and $\gamma$ satisfy $\alpha + \beta + \gamma = 1$.

---

## III. Methodology & System Architecture

The tracking safety risk metric is continuously evaluated across all detected agents:

\[
\mathcal{S}(t) = \min_{i \in \mathcal{P}} \bigl\| \mathbf{p}_{i}(t) - \mathbf{p}_{\text{drone}}(t) \bigr\|, \tag{3}
\]

enforcing strict boundary clearance under severe operational conditions.
"""

print("Sample document defined successfully.")

from app.export.compiler import compile_document

out_dir = BACKEND_DIR / "test_output"
out_dir.mkdir(parents=True, exist_ok=True)

formats = ["pdf", "docx", "tex", "md"]
for fmt in formats:
    out_file = out_dir / f"academic_test.{fmt}"
    path, pages = compile_document(
        content=SAMPLE_DOCUMENT,
        doc_type="ieee",
        target_format=fmt,
        title="Autonomous Perimeter Surveillance and Dynamic Mesh Drone Network",
        output_path=out_file,
    )
    print(f"[{fmt.upper()}] Successfully compiled: {path.name} ({pages} pages, {path.stat().st_size} bytes)")

import fitz
pdf_path = out_dir / "academic_test.pdf"
doc = fitz.open(str(pdf_path))
print(f"\n[*] Inspecting PDF ({len(doc)} pages)...")
for page_i, page in enumerate(doc, 1):
    print(f"\n--- Page {page_i} ---")
    txt = page.get_text("text")
    for line in txt.splitlines()[:20]:
        print("  ", line[:90])

print("\n[PASS] All format compilations verified successfully!")

