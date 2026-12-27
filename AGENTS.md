# AGENTS.md — Punctuation_poetry_RU Project Context

## 1. Project Overview & Tech Stack

- **App / Package:** `PoetryPunctuator` — Russian Poetry Punctuation Corrector (100% local, air-gapped, ZDR)
- **Runtime / SDKs:** Python 3.12 (`.venv/`), Windows 11 CPU-only (fits 8 GB RAM laptops, peak RSS target `<= 1.5 GB`)
- **ML Runtime:** `onnxruntime` (CPUExecutionProvider) + `tokenizers` (Rust) — zero PyTorch in packaged runtime
- **UI / Framework:** FastAPI + Uvicorn (loopback) + PyWebView (`Edge WebView2`) with browser fallback; pure HTML5/CSS3/ES6 file-first 2-pane Russian UI (`.docx`/`.txt` single-file preview + diff highlighting, multi-file batch mode)
- **Document Processing:** `python-docx` for formatting-preserving `.docx` input/output (single & batch)
- **Packaging:** PyInstaller `onedir` bundle (`dist/PoetryPunctuator/PoetryPunctuator.exe` + sidecar `models/`, `~293 MB`) + Inno Setup 6 single-file Windows installer (`installer.iss` -> `dist/installer/PoetryPunctuator-Setup-*.exe`, `~141 MB` LZMA2 compressed)

## 2. Package & Directory Map

- `app/core/` — Poetry slot parser, stanza flattener, strict word-lock aligner, typography normalizer, ONNX inference engine, diff span builder, `.docx`/`.txt` processor and text extractor
- `app/server.py` — Loopback FastAPI backend (status, file preview, single/batch correction, `.docx` export, `no-store` static middleware)
- `app/window_manager.py` — PyWebView desktop window and native Windows file/save/explorer dialogs
- `app/static/` — Offline HTML5/CSS3/ES6 2-pane Russian UI (`index.html`, `css/styles.css`, `js/app.js`)
- `benchmark/` — Wikisource Yesenin 1910–1915 dataset fetcher, metrics, candidate adapters, and benchmark runner (`benchmark/results/yesenin_benchmark.md`)
- `tests/` — Pytest unit and integration tests
- `poetry-punctuator.spec`, `build_exe.bat`, `installer.iss`, `build_installer.bat` — PyInstaller `onedir` build spec and Inno Setup 6 single-file Windows installer scripts
- `models/` — Winning local ONNX model weights (gitignored, excluded from Gortex)
- `docs/` — Evergreen reference and strategy documentation
- `plans/` — Dated plans (`plans/<category>/YYYY-MM-DD_<topic>.md`) indexed in `plans/README.md`
- `secrets/` — Local-only credentials and `.env` (gitignored, excluded from Gortex, off-limits to AI agents)

## 3. Build, Test & Verification Commands

- **Activate venv:** `.\.venv\Scripts\Activate.ps1`
- **Test:** `.\.venv\Scripts\pytest.exe -v`
- **Fetch Benchmark Data:** `.\.venv\Scripts\python.exe benchmark/fetch_yesenin.py --limit 50`
- **Run Benchmark:** `.\.venv\Scripts\python.exe benchmark/run_benchmark.py`
- **Build Portable App:** `.\build_exe.bat`
- **Build Single-File Installer:** `.\build_installer.bat` (requires Inno Setup 6; auto-runs `build_exe.bat` if `dist/PoetryPunctuator/` is missing)

## 4. Guardrails & Invariants

- **Secrets Lockout:** Anything inside `secrets/` is 100% off-limits to AI agents, Git, and Gortex. Never read, list, search, edit, create files in, copy, or reference `secrets/`. Document required env vars only in `.env.example`.
- **Plans & Docs Separation:** Save point-in-time implementation plans under `plans/<category>/YYYY-MM-DD_<topic>.md` and index them in `plans/README.md`. Keep evergreen reference/strategy docs in `docs/`.
- **Media Assets:** Raster images, video, and audio are ignored by default in `.gitignore`; only `.svg` and code-bundled images (e.g., `res/`, `src/main/assets/`, `public/`, `src/assets/`) are tracked.

## 5. Version Release & Docs Sync Checklist

Whenever bumping versions or completing a notable milestone, update these four docs in the same commit/PR:

1. **`ROADMAP.md`:** Add a new `### vX.Y.Z — YYYY-MM-DD` entry at the top of **Version History** and update **Planned Milestones**.
2. **`README.md`:** Update only what changed (features, structure, setup/test commands).
3. **`AGENTS.md`:** Update directory map, commands, or guardrails if architecture or workflows changed (keep concise).
4. **`plans/README.md`:** Mark completed plans as `Implemented` and link any new dated plans.
