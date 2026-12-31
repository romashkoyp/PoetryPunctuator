# PoetryPunctuator (`Punctuation_poetry_RU`)

**100% local, offline (ZDR) punctuation corrector for Russian poetry** on Windows 11.  
Runs without internet access, GPU, or Python installation — built for standard laptops (including **8 GB RAM**).

**Download:** [Latest Windows release](https://github.com/romashkoyp/PoetryPunctuator/releases/latest)

---

## Quick Start

1. **Download & install (or extract):** Download the single-file Windows installer from [GitHub Releases](https://github.com/romashkoyp/PoetryPunctuator/releases/latest) (or run a locally built `dist/installer/PoetryPunctuator-Setup-0.2.1.exe`, per-user install, no admin rights required) — or copy the portable folder `dist/PoetryPunctuator/` to any convenient location (Desktop, Documents, or a USB drive).
2. Launch **Пунктуация стихов (PoetryPunctuator)** from the Start Menu/Desktop shortcut or double-click **`PoetryPunctuator.exe`** — no internet connection is required even on first launch (or run `.\.venv\Scripts\python.exe main.py` from source).
3. Choose a correction mode:
   - **Gentle Mode (`Бережный режим`, default, left)** — preserves your authorial `!`, `?`, `...`, and `—` while fixing commas, periods, and colons.
   - **Full Restoration (`Полная расстановка`, right)** — restores all punctuation marks from scratch (suitable for unpunctuated text).
4. Click **Select files (`Выбрать файлы (.docx, .txt)`)** to pick one or multiple `.docx` / `.txt` files:
   - **Single file:** a read-only source preview panel appears on the left showing the file's text.
   - **Multiple files:** source and result text previews are skipped for batch processing.
5. Click **Correct punctuation (`Исправить пунктуацию`)**:
   - Each corrected file is saved next to its original as `<name>_punctuated.<ext>` (never overwriting originals). `.docx` run-level formatting (fonts, bold, italic, alignment) is preserved, and titles, dates, and `* * *` dividers are skipped automatically.
   - **Single file:** displays the corrected text on the right with toggleable diff highlighting — **added** (green), **replaced** (amber), and **removed** (red strikethrough) — along with **Copy**, **Save `.docx`**, and **Open folder** actions.
   - **Multiple files:** displays per-file result cards with summary stats and **Open folder** buttons.

**Integrity guarantee:** words, rhymes, combining acute stress marks (for example, `провто́рить`), and line breaks are never modified.

---

## Benchmark Results (Yesenin 1910–1915, Wikisource)

Dataset: 40 modern-orthography poems (`614` lines, `2,767` words, all 8 punctuation classes). Full report: [`benchmark/results/yesenin_benchmark.md`](benchmark/results/yesenin_benchmark.md).

| Model | Disk Size | Peak RSS | Median / Poem | Word/Line Lock | Strict F1 (`strip_all`) | Soft F1 (`strip_all`) | Gentle Mode (`draft`) |
| --- | ---: | ---: | ---: | :---: | ---: | ---: | ---: |
| `RUPunct_small` (INT8) | 30.2 MB | 148.0 MB | 0.007 s | 100%/100% | 0.5115 | 0.5439 | — |
| `Horizon-Labs small` (INT8) | 288.8 MB | 612.3 MB | 0.116 s | 100%/100% | 0.5798 | 0.6067 | — |
| `RUPunct_big` (FP32) | 681.8 MB | 1134.6 MB | 0.158 s | 100%/100% | 0.6131 | 0.6724 | 0.6781 |
| **`RUPunct_big` (INT8) ✅** | **173.8 MB** | **364.4 MB** | **0.090 s** | **100%/100%** | **0.6124** | **0.6605** | **0.6817** |

Stanza-flattening ablation (`stanza_flat` vs. raw line-by-line input): **`0.6131` vs. `0.3662`** (`+24.7` F1 points).

---

## Development & Packaging

```powershell
# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Run automated tests (32 unit, live ONNX, DOCX, and API tests)
.\.venv\Scripts\pytest.exe -v

# Fetch Yesenin corpus and run benchmark
.\.venv\Scripts\python.exe benchmark/fetch_yesenin.py --limit 50
.\.venv\Scripts\python.exe benchmark/run_benchmark.py

# Install winning model into models/
.\.venv\Scripts\python.exe scripts/install_winning_model.py

# Run desktop app from source
.\.venv\Scripts\python.exe main.py

# Build portable Windows bundle at dist\PoetryPunctuator\
.\build_exe.bat

# Build single-file Windows installer at dist\installer\PoetryPunctuator-Setup-*.exe (requires Inno Setup 6)
.\build_installer.bat
```
