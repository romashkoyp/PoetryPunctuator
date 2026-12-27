# Punctuation_poetry_RU — Version History & Roadmap

Tracks what shipped in each release and upcoming milestones.

---

## Version History

### v0.2.1 — 2026-12-27

- **File-First Desktop UI Simplification:**
  - Removed raw text pasting, drag-and-drop file handling (with a `window` `dragover`/`drop` guard preventing accidental navigation), line-capitalization toggle, visible offline status badge, and custom output folder selection (corrected files always save next to their originals as `<name>_punctuated.<ext>`).
  - Made Gentle Mode (`Бережный режим`) the default mode positioned on the left, with Full Restoration (`Полная расстановка`) on the right.
- **Single-File Preview & Diff Highlighting Fix:**
  - Added conditional read-only source preview (`POST /api/preview/file`, `POST /api/preview/upload`) shown only when exactly 1 file is selected; multi-file batches skip both source and result text previews.
  - Added `include_preview` to `POST /api/correct/files` (defaulting to single-file mode) and browser-fallback JSON endpoint `POST /api/correct/upload-result` with optional diff spans and base64 download payload.
  - Replaced `build_diff_spans` with a line-by-line token `difflib.SequenceMatcher` diff supporting `added`, `replaced`, and `removed` spans, typography normalization diffs, Russian combining stress marks, and `***` divider lines.
  - Upgraded diff highlight styling (green/amber/red strikethrough + legend), added `[hidden] { display: none !important; }` CSS enforcement, and added `Cache-Control: no-store` middleware for static assets.
  - Expanded automated test suite to 32 passing tests.
- **Single-File Windows Installer (Inno Setup 6):**
  - Added UTF-8 BOM `installer.iss` (Russian & English wizard, per-user default via `PrivilegesRequired=lowest`, Start Menu and optional Desktop shortcuts, LZMA2 solid compression) and `build_installer.bat` (auto-builds `dist/PoetryPunctuator/` if missing, locates `ISCC.exe`, compiles `dist/installer/PoetryPunctuator-Setup-0.2.1.exe` at `140.8 MB` from the `293.1 MB` bundle).

### v0.2.0 — 2026-12-27

- **Phase 1 — Benchmark & Model Selection:**
  - Built batched MediaWiki dataset fetcher (`benchmark/fetch_yesenin.py`) caching 40 modern-orthography Yesenin 1910–1915 poems (`614` lines, `2,767` words).
  - Implemented poetry slot parser (including intra-word hyphens and combining acute stress marks `U+0301`), stanza flattener (`+24.7` F1 over raw line-by-line input), strict word/line-lock aligner, `Полная расстановка` / `Бережный режим` merger, and Russian typography normalizer.
  - Benchmarked 4 compact ONNX candidates in isolated subprocesses (`benchmark/results/yesenin_benchmark.md`) and selected **`rupunct_big_int8`** (`173.8 MB` disk, `364.4 MB` Peak RSS, `0.090s`/poem, `100%/100%` Word/Line Lock, `0.6124` Strict F1 `strip_all`, `0.6817` Strict F1 `Бережный режим`).
- **Phase 2 — Desktop App & Air-Gapped Bundle:**
  - Built `PunctuationEngine` (`onnxruntime` CPU + Rust `tokenizers`, zero PyTorch), multi-poem `poem_segmenter.py`, and run-level formatting-preserving `docx_processor.py` (single & batch `.docx`/`.txt`).
  - Built FastAPI + PyWebView (`Edge WebView2`) desktop shell with native Windows dialogs and offline Russian 2-pane UI (`Полная расстановка` / `Бережный режим`, capitalization toggle, diff highlights, 1-click Copy / Save `.docx`).
  - Added `scripts/install_winning_model.py`, `poetry-punctuator.spec`, `build_exe.bat`, and headless `--self-check` verification hook.
  - All 26 automated tests (unit, live ONNX, `.docx` round-trip, FastAPI integration) passing.

### v0.1.0 — 2026-12-27

- Initial project scaffold (`AGENTS.md`, `ROADMAP.md`, `plans/`, `docs/`, `.gitignore`, `.gortex.yaml`).

---

## Planned Milestones

### v0.3.0 — Future Enhancements

- Optional poetry-specific post-processing evaluation (e.g., guarding against spurious `.` before lowercase continuations or conjunctions `и`/`а`/`но`, measured on a held-out Pushkin/Blok/Akhmatova Wikisource split).
- Optional custom `.ico` app icon in `assets/icon.ico`.
- Optional per-line undo/reject diff review toggle for editors working on book manuscripts.
