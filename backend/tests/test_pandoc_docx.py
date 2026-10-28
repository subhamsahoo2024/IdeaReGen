"""
Test for Project Report Compilation Engine (Single-column, code blocks, tables, headers).
"""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.export.compiler import compile_dual_deliverables

SAMPLE_REPORT_MD = r"""# Autonomous Perimeter Surveillance Engineering Report

## Executive Summary
This engineering project report details the design, hardware bill of materials, software architecture, and benchmark evaluations for an autonomous perimeter monitoring system.

## I. System Architecture & Algorithms
The core control loop executes on edge compute hardware:

```python
def compute_control_allocation(error_vector: list, gain: float = 0.85) -> list:
    # Computes drone motor thrust vector based on sensor error
    thrust = [e * gain for e in error_vector]
    return [max(0.0, min(100.0, t)) for t in thrust]
```

The system minimizes total power draw while preserving continuous radio mesh coverage across all agents.

## II. Hardware Specifications & Power Metrics
Table 1 outlines the component trade-offs:

| Subsystem | Hardware Component | Nominal Power | Protocol / Interface |
| :--- | :--- | :--- | :--- |
| Compute | Jetson Orin Nano 8GB | 7 W - 15 W | PCIe / MIPI-CSI |
| Thermal Camera | FLIR Lepton 3.5 | 160 mW | SPI + I2C |
| Mesh Transceiver | Dual-band ESP32-S3 | 240 mW | UART / ESP-NOW |

## III. Verification Results
Field trials confirm persistent multi-drone perimeter tracking with < 20 ms perception-to-actuation latency.
"""


def main():
    print("=== Testing Project Report Compilation Engine ===")
    out_dir = BACKEND_DIR / "tests" / "test_output" / "report_verify"
    out_dir.mkdir(parents=True, exist_ok=True)

    results = compile_dual_deliverables(
        content=SAMPLE_REPORT_MD,
        doc_type="report",
        title="Autonomous Perimeter Surveillance Engineering Report",
        output_dir=out_dir,
        safe_title="engineering_report_sample",
    )

    for fmt, (path, pages) in results.items():
        print(f"  [{fmt.upper()}] {path.name} ({pages} pages, {path.stat().st_size:,} bytes)")

    # Verify Report DOCX
    docx_path = results["docx"][0]
    from docx import Document
    doc = Document(str(docx_path))
    print(f"Report DOCX paragraphs: {len(doc.paragraphs)}, tables: {len(doc.tables)}")
    assert len(doc.tables) >= 1, "Report DOCX missing tables!"

    # Verify single column in report
    sec = doc.sections[0]
    cols = sec._sectPr.xpath('./w:cols')
    # Either cols has num="1" or no cols tag (default single column)
    num_cols = cols[0].get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}num") if cols else "1"
    print(f"Report column count: {num_cols or '1 (standard single)'}")
    assert num_cols in (None, "1"), f"Report should be single column, got {num_cols}!"

    # Verify Report PDF
    pdf_path = results["pdf"][0]
    assert pdf_path.exists() and pdf_path.stat().st_size > 1000
    print(f"Report PDF size: {pdf_path.stat().st_size:,} bytes")

    print("[SUCCESS] Project Report compilation verified successfully!")


if __name__ == "__main__":
    main()
