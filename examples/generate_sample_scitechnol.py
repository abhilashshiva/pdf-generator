"""Minimal offline example showing how to generate a 3-page SciTechnol PDF
from your own journal metadata without any external LLM API keys.

Run from the repository root:
    PYTHONPATH=. python examples/generate_sample_scitechnol.py
"""
import shutil
from pathlib import Path
from fastapi.testclient import TestClient
from Apps.app import app


def main() -> None:
    out_dir = Path("generated_pdfs") / "sample"
    out_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "overwrite": True,
        "journal": {
            "id": "sm1001",  # max 6 chars
            "topic": "Sample Editorial Title for Portable Testing",
            "journalName": "Sample SciTechnol Journal",
            "shortJournalName": "SSJ",
            "type": "Editorial Article",
            "author": "Alex Mercer",
            "email": "alexmercer@gmail.com",
            "brandName": "scitechnol.tex",
            "authorsDepartment": "Department of Applied Sciences, University, Zurich, Switzerland",
            "received": "2026-01-07",
            "manuscriptNo": "ssj-26-100001",
            "volume": 1,
            "issues": 1,
            "pdfNo": 1,
            "ISSN": "0000-0000",
            "doi": "10.4172/ssj.1000201",
            "parentLink": "https://www.scitechnol.com/",
        },
        "title": "Sample Editorial Title for Portable Testing",
        "abstract": "This sample editorial demonstrates offline PDF generation using the SciTechnol LaTeX template.",
        "keywords": ["sample", "editorial", "offline generation", "LaTeX"],
        "introduction": "Offline PDF generation allows teams to produce publication-ready PDFs reliably [1].",
        "description": "Templates under Apps/templates/ support multiple journal layouts without external API calls [2].",
        "discussion": "",
        "summary": "Replace this payload with your own CSV or Excel rows to batch-generate issues.",
        "content": {
            "1": {
                "author": "A. Mercer",
                "authors_short": "A. Mercer",
                "title": "Portable document generation workflows",
                "journal": "SSJ",
                "journalShortName": "SSJ",
                "year": 2025,
                "published": "2025",
                "volume": "1",
                "issue": "1",
                "pages": "10-18",
                "pageRangeOrNumber": "10-18",
                "DOI": "10.4172/ssj.2025.1001",
                "url": "https://doi.org/10.4172/ssj.2025.1001",
                "parentLink": "https://doi.org/10.4172/ssj.2025.1001",
            }
        },
    }

    client = TestClient(app)
    resp = client.post("/pipeline/generate-local", json=payload)
    print(f"HTTP {resp.status_code}")
    if resp.status_code != 200:
        raise RuntimeError(resp.text)

    src = Path("Apps") / "DB" / "PDFStorePulsus" / "sm1001" / "sm1001.pdf"
    dst = out_dir / "ssj-26-100001.pdf"
    shutil.copy2(src, dst)
    print(f"Generated: {dst} ({dst.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
