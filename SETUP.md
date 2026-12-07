# Portable PDF Generator Setup Guide

This repository contains everything needed to run the **PDF Generator** on another PC (both the FastAPI web server and offline batch PDF generation via `/pipeline/generate-local`).

## 1. Prerequisites

1. **Python 3.10+** (recommended: 3.11 or 3.12)
2. **LaTeX Distribution with `xelatex`**
   - **Windows:** Install [MiKTeX](https://miktex.org/download) (enable *"Install missing packages on-the-fly: Yes"* during setup).
   - **macOS:** Install MacTeX (`brew install --cask mactex`).
   - **Linux (Ubuntu/Debian):** `sudo apt-get install texlive-xetex texlive-fonts-recommended texlive-latex-extra`

Verify `xelatex` is on your PATH:
```bash
xelatex --version
```

## 2. Install Python Dependencies

```bash
git clone https://github.com/abhilashshiva/pdf-generator.git
cd pdf-generator

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

*(Optional)* If you plan to use online LLM routes, copy `.env.example` to `.env` and fill in your API keys. **Offline batch generation (`/pipeline/generate-local`) does not require any API keys.**

## 3. Run the Web Server

```bash
python run.py
```
Or on Windows, double-click `runServer.bat`.

## 4. Offline Batch PDF Generation (For Your Own Journals)

You can generate PDFs offline without external API calls using FastAPI's `TestClient` against `/pipeline/generate-local` (see `examples/generate_sample_scitechnol.py`):

```powershell
# Windows PowerShell:
$env:PYTHONPATH="."
.\.venv\Scripts\python.exe examples\generate_sample_scitechnol.py
```

Available templates in `Apps/templates/`:
- `scitechnol.tex` (SciTechnol two-column journal layout)
- `omics.tex`, `hilaris.tex`, `imedpub.tex`, `iomc.tex`, `alliedAcademy.tex`, `itmedical.tex`, `Irjesti.tex`

Generated PDFs are written to `Apps/DB/PDFStorePulsus/<journal_id>/<journal_id>.pdf` and can be copied into your own `issue_releases/<publisher>/<journal>/issue<1..4>/` folders.
